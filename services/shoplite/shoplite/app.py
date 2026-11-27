"""ShopLite: three tiny services (gateway -> orders -> payments), one codebase, SERVICE_NAME selects.

It is the *target* system for NightWatch, so it is deliberately simple, deterministic and
fault-injectable. Faults are toggled through token-protected /_admin endpoints that exist only
when NW_ADMIN=1. In Phase 1 a "deploy" is simulated by a flag plus a deploy event; Phase 2
swaps pre-built good/bad images so rollback and counterfactual replay are real image swaps.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import re
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Mapping

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route

from .common import faults, logs, tracing
from .common.config import Config
from .common.metrics import Metrics

MAX_BODY = 16_384
CODE_RE = re.compile(r"^[A-Z0-9]{3,16}$")
SKU_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


# ------------------------------------------------------------------ orders business logic
@dataclass(frozen=True)
class Discount:
    percent: int


DISCOUNTS = {"SAVE10": Discount(10), "VIP20": Discount(20), "WELCOME5": Discount(5)}
# The "v1.4.x refactor" table: it forgot codes that were still in use.
DISCOUNTS_V2 = {"SAVE10": Discount(10)}


def validate_order(body: Any) -> tuple[list[dict[str, Any]], str | None]:
    if not isinstance(body, dict) or set(body) - {"items", "discount_code", "order_id"}:
        raise ValueError("unexpected fields")
    items = body.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        raise ValueError("items must be a list of 1..20")
    for it in items:
        if (not isinstance(it, dict) or set(it) != {"sku", "qty", "price_cents"}
                or not isinstance(it["sku"], str) or not SKU_RE.match(it["sku"])
                or type(it["qty"]) is not int or not 1 <= it["qty"] <= 99
                or type(it["price_cents"]) is not int or not 1 <= it["price_cents"] <= 1_000_000):
            raise ValueError("bad item")
    code = body.get("discount_code")
    if code is not None and (not isinstance(code, str) or not CODE_RE.match(code)):
        raise ValueError("bad discount_code")
    return items, code


def compute_total(items: list[dict[str, Any]], code: str | None, buggy: bool) -> int:
    subtotal = sum(i["qty"] * i["price_cents"] for i in items)
    if code is None:
        return subtotal
    if buggy:
        discount = DISCOUNTS_V2.get(code)       # BUG: no None check; unknown codes -> AttributeError
        return subtotal - subtotal * discount.percent // 100  # type: ignore[union-attr]
    found = DISCOUNTS.get(code)
    return subtotal - subtotal * found.percent // 100 if found else subtotal


# ------------------------------------------------------------------------------ factory
def create_app(env: Mapping[str, str] | None = None) -> Starlette:
    cfg = Config.from_env(env if env is not None else os.environ)
    logs.configure(cfg.service)
    metrics = Metrics(cfg.service)
    state: dict[str, Any] = {"fault": faults.FaultSpec(), "orders": OrderedDict()}

    async def healthz(_: Request) -> JSONResponse:
        return JSONResponse({"ok": True, "service": cfg.service})

    async def metrics_ep(_: Request) -> PlainTextResponse:
        return PlainTextResponse(metrics.render())

    async def read_json(request: Request) -> Any:
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise ValueError("body too large")
        import json
        return json.loads(raw or b"{}")

    # ---- gateway
    async def checkout(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            validate_order(body)
        except ValueError:
            return JSONResponse({"error": "bad_request"}, status_code=400)
        ctx = tracing.current()
        status, resp = await tracing.call_service(
            peer="orders", url=f"{cfg.orders_url}/orders", timeout_s=cfg.orders_timeout_s, retries=0,
            payload={**body, "order_id": "o-" + ctx.trace_id[:12]})
        if status == 200:
            return JSONResponse(resp)
        logs.log("WARNING", "checkout failed upstream", trace_id=ctx.trace_id, span_id=ctx.span_id, upstream_status=status)
        return JSONResponse({"error": "upstream_failed", "upstream_status": status}, status_code=502)

    # ---- orders
    async def create_order(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            items, code = validate_order(body)
            order_id = str(body.get("order_id", ""))
            if not re.match(r"^o-[0-9a-f]{12}$", order_id):
                raise ValueError("bad order_id")
        except ValueError:
            return JSONResponse({"error": "bad_request"}, status_code=400)
        ctx = tracing.current()
        buggy = state["fault"].kind == "null_deref_orders" and faults.applies(state["fault"], ctx.trace_id)
        total = compute_total(items, code, buggy)       # may raise: the middleware logs + returns 500
        status, _ = await tracing.call_service(
            peer="payments", url=f"{cfg.payments_url}/charge", timeout_s=cfg.payments_timeout_s,
            retries=cfg.payments_retries, payload={"order_id": order_id, "amount_cents": total})
        if status != 200:
            logs.log("ERROR", "payment failed", trace_id=ctx.trace_id, span_id=ctx.span_id, payments_status=status)
            return JSONResponse({"error": "payment_timeout" if status == 0 else "payment_failed"},
                                status_code=504 if status == 0 else 502)
        orders: OrderedDict[str, int] = state["orders"]
        orders[order_id] = total
        while len(orders) > 10_000:
            orders.popitem(last=False)
        logs.log("INFO", "order created", trace_id=ctx.trace_id, span_id=ctx.span_id, order_id=order_id, total_cents=total)
        return JSONResponse({"order_id": order_id, "total_cents": total})

    # ---- payments
    async def charge(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            if (not isinstance(body, dict) or set(body) != {"order_id", "amount_cents"}
                    or type(body["amount_cents"]) is not int or body["amount_cents"] < 0):
                raise ValueError("bad charge")
        except ValueError:
            return JSONResponse({"error": "bad_request"}, status_code=400)
        ctx = tracing.current()
        digest = hashlib.sha256(str(body["order_id"]).encode()).digest()
        delay = 0.010 + digest[0] / 255 * 0.010          # 10-20 ms, deterministic per order
        spec: faults.FaultSpec = state["fault"]
        if spec.kind == "slow_payments" and faults.applies(spec, ctx.trace_id):
            delay += spec.delay_ms / 1000
        await asyncio.sleep(delay)
        logs.log("INFO", "charge accepted", trace_id=ctx.trace_id, span_id=ctx.span_id, order_id=body["order_id"])
        return JSONResponse({"charge_id": "ch-" + digest.hex()[:12]})

    # ---- admin (simulation controls; disabled unless NW_ADMIN=1; never published by compose)
    def admin_guard(request: Request) -> JSONResponse | None:
        if not cfg.admin_enabled:
            return JSONResponse({"error": "not_found"}, status_code=404)
        supplied = request.headers.get("x-nw-admin-token", "")
        if not hmac.compare_digest(supplied.encode(), cfg.admin_token.encode()):
            return JSONResponse({"error": "forbidden"}, status_code=403)
        return None

    async def admin_fault(request: Request) -> JSONResponse:
        if (denied := admin_guard(request)) is not None:
            return denied
        try:
            spec = faults.parse_fault(cfg.service, await read_json(request))
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        state["fault"] = spec
        logs.log("INFO", "fault configuration changed", event="fault_set", fault_kind=spec.kind)
        return JSONResponse({"fault": spec.kind, "pct": spec.pct, "delay_ms": spec.delay_ms})

    async def admin_deploy(request: Request) -> JSONResponse:
        if (denied := admin_guard(request)) is not None:
            return denied
        try:
            d = faults.parse_deploy(await read_json(request))
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        logs.log("INFO", "deploy event", event="deploy", change_id=d["change_id"],
                 change_kind=d["kind"], description=d["description"])
        return JSONResponse({"recorded": d["change_id"]})

    async def admin_emit_log(request: Request) -> JSONResponse:
        if (denied := admin_guard(request)) is not None:
            return denied
        try:
            message = faults.parse_emit_log(await read_json(request))
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        # Deliberately interpolated into msg: this simulates attacker-controlled text reaching logs.
        logs.log("INFO", message, event="app_message")
        return JSONResponse({"emitted": True})

    async def admin_state(request: Request) -> JSONResponse:
        if (denied := admin_guard(request)) is not None:
            return denied
        f: faults.FaultSpec = state["fault"]
        return JSONResponse({"service": cfg.service, "fault": f.kind, "pct": f.pct, "delay_ms": f.delay_ms,
                             "orders_stored": len(state["orders"])})

    routes = [Route("/healthz", healthz), Route("/metrics", metrics_ep),
              Route("/_admin/fault", admin_fault, methods=["POST"]),
              Route("/_admin/deploy", admin_deploy, methods=["POST"]),
              Route("/_admin/emit_log", admin_emit_log, methods=["POST"]),
              Route("/_admin/state", admin_state, methods=["GET"])]
    if cfg.service == "gateway":
        routes.append(Route("/checkout", checkout, methods=["POST"]))
    elif cfg.service == "orders":
        routes.append(Route("/orders", create_order, methods=["POST"]))
    else:
        routes.append(Route("/charge", charge, methods=["POST"]))

    app = Starlette(routes=routes)
    app.add_middleware(tracing.TraceMiddleware, service=cfg.service, metrics=metrics)
    return app
