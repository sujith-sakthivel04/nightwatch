"""Hand-rolled trace propagation (OpenTelemetry-compatible field names, no SDK).

Server span: logged by the middleware for every request.
Client span: logged by `call_service` for every outbound call; it is the parent of the callee's
server span. The `caller -> peer` edges in client-span logs are what the Phase 2 localizer uses to
rebuild the call graph and to find "origin spans" (erroring spans with no erroring child).
"""

from __future__ import annotations

import asyncio
import contextvars
import http.client
import json
import re
import secrets
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from starlette.responses import JSONResponse

from . import logs
from .metrics import Metrics

# Dedicated pool for blocking outbound calls. The default executor is tiny (cpu+4) and would queue
# calls behind slow dependencies, turning a 1 s timeout into multi-second latency and distorting
# every cascade scenario. 64 workers >> the 200 rps ceiling x 1 s timeout used by IncidentBench.
_HTTP_POOL = ThreadPoolExecutor(max_workers=64, thread_name_prefix="nw-http")

_ID_RE = re.compile(r"^[0-9a-f]{16,32}$")


@dataclass(frozen=True)
class TraceCtx:
    trace_id: str
    span_id: str


_CTX: contextvars.ContextVar[TraceCtx] = contextvars.ContextVar("trace_ctx")


def current() -> TraceCtx:
    return _CTX.get()


def _new_id(nbytes: int = 8) -> str:
    return secrets.token_hex(nbytes)


class TraceMiddleware:
    def __init__(self, app: Any, service: str, metrics: Metrics) -> None:
        self.app, self.service, self.metrics = app, service, metrics

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
        tid = headers.get("x-trace-id", "")
        parent = headers.get("x-parent-span-id", "")
        trace_id = tid if _ID_RE.match(tid) else _new_id(16)
        parent_id = parent if _ID_RE.match(parent) else None
        span_id = _new_id()
        token = _CTX.set(TraceCtx(trace_id, span_id))
        start = time.perf_counter()
        status, started = 500, False

        async def send_wrapper(message: Any) -> None:
            nonlocal status, started
            if message["type"] == "http.response.start":
                status, started = message["status"], True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:  # unhandled error in a route: log with a constant template
            where = traceback.extract_tb(exc.__traceback__)[-1].name
            logs.log("ERROR", "Unhandled exception in handler", trace_id=trace_id, span_id=span_id,
                     parent_id=parent_id, where=where, exc_type=type(exc).__name__, exc_msg=str(exc)[:200])
            if not started:
                await JSONResponse({"error": "internal"}, status_code=500)(scope, receive, send_wrapper)
        finally:
            dur = time.perf_counter() - start
            path = scope.get("path", "")
            self.metrics.observe(path, status, dur)
            if path not in ("/metrics", "/healthz"):
                logs.log("ERROR" if status >= 500 else "INFO", "request completed", event="span", kind="server",
                         trace_id=trace_id, span_id=span_id, parent_id=parent_id, route=path,
                         status=status, duration_ms=round(dur * 1000, 1))
            _CTX.reset(token)


def _post(url: str, payload: dict[str, Any], headers: dict[str, str], timeout_s: float) -> tuple[int, dict[str, Any]]:
    parts = urlsplit(url)
    conn = http.client.HTTPConnection(parts.hostname or "", parts.port or 80, timeout=timeout_s)
    try:
        conn.request("POST", parts.path or "/", body=json.dumps(payload), headers=headers)
        resp = conn.getresponse()
        raw = resp.read(65_536)
        try:
            body = json.loads(raw) if raw else {}
        except ValueError:
            body = {}
        return resp.status, body if isinstance(body, dict) else {}
    finally:
        conn.close()


async def call_service(
    *, peer: str, url: str, payload: dict[str, Any], timeout_s: float, retries: int
) -> tuple[int, dict[str, Any]]:
    """POST with trace propagation. status 0 = timeout, -1 = connection error."""
    ctx = current()
    status, body = -1, {}
    for attempt in range(retries + 1):
        client_span = _new_id()
        headers = {"content-type": "application/json", "x-trace-id": ctx.trace_id, "x-parent-span-id": client_span}
        start = time.perf_counter()
        try:
            status, body = await asyncio.get_running_loop().run_in_executor(
                _HTTP_POOL, _post, url, payload, headers, timeout_s)
        except TimeoutError:
            status, body = 0, {}
        except OSError:
            status, body = -1, {}
        dur = time.perf_counter() - start
        logs.log("ERROR" if status in (0, -1) or status >= 500 else "INFO", "outbound call completed",
                 event="span", kind="client", trace_id=ctx.trace_id, span_id=client_span, parent_id=ctx.span_id,
                 peer=peer, status=status, attempt=attempt + 1, duration_ms=round(dur * 1000, 1))
        if 200 <= status < 500:
            break
    return status, body
