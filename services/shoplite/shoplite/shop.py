"""ShopLite checkout service (single process, persistent). One RELEASE per process.

POST /checkout {request_id, items:[{sku,qty}], discount_code?}
  200 accepted (idempotent replays return the original result)   422 rejected by business rules
  409 request_id reused with a changed basket                    503 run sealed (late write refused)
  500 unhandled defect in the release (the v2 incident)
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Mapping

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route

from . import catalog
from .common import logs, tracing
from .common.metrics import Metrics
from .store import Conflict, Sealed, Store

MAX_BODY = 8192
SKU = re.compile(r"^[a-z]{2,8}$")
CODE = re.compile(r"^[A-Z0-9]{3,16}$")


def parse(body: Any) -> tuple[str, list[tuple[str, int]], str | None]:
    if not isinstance(body, dict) or set(body) - {"request_id", "items", "discount_code"} or "request_id" not in body:
        raise ValueError("unexpected fields")
    rid = body["request_id"]
    try:
        rid = str(uuid.UUID(rid))
    except (ValueError, AttributeError, TypeError):
        raise ValueError("bad request_id") from None
    items = body.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 16:
        raise ValueError("items must be 1..16")
    out = []
    for it in items:
        if (not isinstance(it, dict) or set(it) != {"sku", "qty"} or not isinstance(it["sku"], str)
                or not SKU.match(it["sku"]) or type(it["qty"]) is not int):
            raise ValueError("bad item")
        out.append((it["sku"], it["qty"]))
    code = body.get("discount_code")
    if code is not None and (not isinstance(code, str) or not CODE.match(code)):
        raise ValueError("bad discount_code")
    return rid, out, code


class SpanBuffer:
    """Batches spans to the database off the request path. Telemetry must never break or slow serving: errors are
    counted and dropped, never raised."""

    def __init__(self, store: Store, run: str, every_s: float = 0.25) -> None:
        self.store, self.run, self.every = store, run, every_s
        self._buf: list[dict] = []
        self._lock = threading.Lock()
        self.dropped = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def add(self, span: dict) -> None:
        with self._lock:
            self._buf.append(span)

    def flush(self) -> None:
        with self._lock:
            batch, self._buf = self._buf[:500], self._buf[500:]
        if batch:
            try:
                self.store.spans(self.run, batch)
            except Exception:
                self.dropped += len(batch)

    def _loop(self) -> None:
        while not self._stop.wait(self.every):
            self.flush()

    def close(self) -> None:
        self._stop.set()
        self._t.join(2)
        while self._buf:
            self.flush()


def create_shop_app(env: Mapping[str, str], store: Store) -> Starlette:
    release = catalog.RELEASES[env.get("RELEASE", "healthy")]
    run = str(uuid.UUID(env["RUN_ID"]))
    delay_s = float(env.get("PAYMENT_LATENCY_MS", "0")) / 1000
    logs.configure("shop")
    metrics = Metrics("shop")
    span_run = str(uuid.UUID(env["SPAN_RUN_ID"])) if env.get("SPANS") == "1" else None
    spans = SpanBuffer(store, span_run) if span_run else None

    async def healthz(_: Request) -> JSONResponse:
        return JSONResponse({"ok": True, "service": "shop", "release": release.name, "run": run})

    async def metrics_ep(_: Request) -> PlainTextResponse:
        return PlainTextResponse(metrics.render())

    async def checkout(request: Request) -> JSONResponse:
        t_wall, t0 = time.time(), time.perf_counter()
        meta: dict = {}
        resp = await _checkout(request, meta)
        if spans is not None:
            ctx = tracing.current()
            spans.add({"trace": ctx.trace_id, "span": ctx.span_id, "route": "/checkout", "status": str(resp.status_code),
                       "start": datetime.fromtimestamp(t_wall, tz=timezone.utc).isoformat(),
                       "dur_us": int((time.perf_counter() - t0) * 1e6),
                       "attrs": {"code": meta.get("code") or "-", "release": release.name}})
        return resp

    async def _checkout(request: Request, meta: dict) -> JSONResponse:
        raw = await request.body()
        try:
            if len(raw) > MAX_BODY:
                raise ValueError("body too large")
            rid, items, code = parse(json.loads(raw or b"{}"))
            meta["code"] = code
        except (ValueError, json.JSONDecodeError):
            return JSONResponse({"error": "bad_request"}, status_code=400)
        ctx = tracing.current()
        if release.flaky_pct and int(hashlib.sha256(rid.encode()).hexdigest()[:8], 16) % 100 < release.flaky_pct:
            return JSONResponse({"error": "internal"}, status_code=500)
        if release.delay_ms:
            await asyncio.sleep(release.delay_ms / 1000)
        if release.flaky_pm and int(hashlib.sha256(rid.encode()).hexdigest()[8:16], 16) % 1000 < release.flaky_pm:
            return JSONResponse({"error": "internal"}, status_code=500)
        basket = [{"sku": s, "qty": q} for s, q in items] + ([{"discount": code}] if code else [])
        try:
            if any(not 1 <= q <= 99 for _, q in items):
                total = None
            else:
                total = catalog.order_total(release, items, code)      # a KeyError here IS the v2 defect -> 500
        except catalog.UnknownProduct:
            total = None
        except KeyError:
            logs.log("ERROR", "unhandled discount lookup failure", trace_id=ctx.trace_id, span_id=ctx.span_id, where="order_total")
            return JSONResponse({"error": "internal"}, status_code=500)
        try:
            if total is None:
                await run_in_threadpool(store.begin, run, rid, basket, 0)
                await run_in_threadpool(store.reject, run, rid)
                return JSONResponse({"error": "rejected"}, status_code=422)
            state = await run_in_threadpool(store.begin, run, rid, basket, total)
            if state == "REJECTED":
                return JSONResponse({"error": "rejected"}, status_code=422)
            if state != "COMMITTED":
                if delay_s:
                    await asyncio.sleep(delay_s)                      # the payment provider call
                charge = catalog.charge_amount(release, items, code)
                await run_in_threadpool(store.commit, run, rid, total, charge)
            done = await run_in_threadpool(store.get, run, rid)
        except Conflict:
            return JSONResponse({"error": "request_id_conflict"}, status_code=409)
        except Sealed:
            return JSONResponse({"error": "run_sealed"}, status_code=503)
        assert done is not None
        logs.log("INFO", "checkout committed", trace_id=ctx.trace_id, span_id=ctx.span_id, order_id=done.order_id)
        return JSONResponse({"order_id": done.order_id, "total_paise": done.order_amount, "charged_paise": done.charge_amount})

    routes = [Route("/healthz", healthz), Route("/metrics", metrics_ep), Route("/checkout", checkout, methods=["POST"])]
    @contextlib.asynccontextmanager
    async def lifespan(_: Starlette):
        yield
        if spans is not None:
            await run_in_threadpool(spans.close)

    app = Starlette(routes=routes, lifespan=lifespan)
    app.add_middleware(tracing.TraceMiddleware, service="shop", metrics=metrics)
    return app


def create_app() -> Starlette:                  # uvicorn --factory shoplite.shop:create_app
    from .store import PgStore
    return create_shop_app(os.environ, PgStore(os.environ["DATABASE_URL"]))
