"""Live console: a small HTTP API with a Server-Sent-Events stream, and a static page on top of it.

What it is: a read surface over the incident log (list, detail, live event stream, postmortem) plus operator actions that go through the
SAME database functions as the CLI (approve, revoke, resolve a quarantine). It adds no authority of its own: every rule (digest binding,
stale receipt, one action per service, expiry) is enforced by the database, and the console only reports the refusal.

Security posture (this is a local operator tool, not an internet service):
  * binds 127.0.0.1 by default; reads need no token, every mutating call needs `Authorization: Bearer <NW_CONSOLE_TOKEN>`
    (constant-time compared); with no token configured, mutating calls are disabled, not open
  * the token travels in a header, never a cookie, so a page on another origin cannot make the browser send it (no CSRF surface)
  * reads go through the read-only database role; operator calls use the operator role bound to ONE operator identity and scope
  * incident text (which can contain hostile telemetry) is only ever inserted into the page with textContent, never as HTML;
    a strict Content-Security-Policy forbids inline script and any outside origin
  * request bodies are capped; ids are parsed as UUIDs before they touch SQL
  * EXECUTE is available only when a demo executor is configured and reports its runtime as SIMULATED; a real deployment runs the
    executor as its own process under its own role and the console never holds that role
Not built: per-user accounts, TLS (put it behind a proxy), audit of reads, rate limiting."""
from __future__ import annotations

import asyncio
import hmac
import json
import re
import uuid
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Route

from . import postmortem
from .executor import ExecError, Executor
from .replay.sqlio import Sql, lit

STATIC = Path(__file__).with_name("console_static")
MAX_BODY = 4096
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
HEADERS = {"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"}
INC_RE = re.compile(r"^[0-9a-fA-F-]{36}$")


def _uuid(s: str) -> str:
    try:
        return str(uuid.UUID(s))
    except (ValueError, AttributeError, TypeError):
        raise ValueError("not a valid id") from None


def create_app(sql: Sql, *, token: str | None, operator: str, scope: str | None = None, executor: Executor | None = None, poll_s: float = 1.0) -> Starlette:
    operator, scope = _uuid(operator), (_uuid(scope) if scope else None)      # scope=None: show every incident; the database still checks the operator per scope
    R = lambda q: sql.run("nw_reader", q)                                                  # noqa: E731

    def js(data, status=200):
        return JSONResponse(data, status_code=status, headers=HEADERS)

    def err(msg, status):
        return js({"error": msg}, status)

    def authed(request: Request) -> bool:
        if not token:
            return False
        got = request.headers.get("authorization", "")
        return got.startswith("Bearer ") and hmac.compare_digest(got[7:].encode(), token.encode())

    async def body(request: Request) -> dict:
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise ValueError("body too large")
        d = json.loads(raw or b"{}")
        if not isinstance(d, dict):
            raise ValueError("body must be an object")
        return d

    def in_scope(inc: str) -> bool:
        return bool(R(f"SELECT 1 FROM ctl.incident WHERE id={lit(inc)}::uuid" + (f" AND scope={lit(scope)}::uuid" if scope else "")))

    def scope_of_incident(inc: str) -> str:
        rows = R(f"SELECT scope FROM ctl.incident WHERE id={lit(inc)}::uuid")
        if not rows:
            raise ExecError("no such incident")
        return rows[0][0]

    def scope_of_action(act: str) -> str:
        rows = R(f"SELECT scope FROM ctl.action WHERE id={lit(act)}::uuid")
        if not rows:
            raise ExecError("no such action")
        return rows[0][0]

    # ------------------------------------------------------------------ reads
    async def page(request: Request) -> Response:
        return Response((STATIC / "index.html").read_text(encoding="utf-8"), media_type="text/html", headers=HEADERS)

    async def asset(request: Request) -> Response:
        name = request.path_params["name"]
        types = {"console.js": "text/javascript", "console.css": "text/css", "favicon.svg": "image/svg+xml"}
        if name not in types:
            return err("not found", 404)
        return Response((STATIC / name).read_text(encoding="utf-8"), media_type=types[name], headers=HEADERS)

    async def config(request: Request) -> Response:
        return js({"mutations_enabled": bool(token), "execute_enabled": executor is not None,
                   "runtime": "SIMULATED (in-memory)" if executor is not None else None, "operator": operator})

    async def incidents(request: Request) -> Response:
        rows = R("SELECT i.id,i.phase,i.created,i.epoch,i.seq,coalesce(i.parent::text,''),coalesce(r.decision::text,''),coalesce(a.status::text,'') "
                 f"FROM ctl.incident i LEFT JOIN ctl.receipt r ON r.incident=i.id LEFT JOIN ctl.action a ON a.incident=i.id "
                 f"{'WHERE i.scope=' + lit(scope) + '::uuid ' if scope else ''}ORDER BY i.created DESC LIMIT 50")
        return js([{"id": a, "phase": b, "created": c, "epoch": int(d), "events": int(e), "parent": f or None, "decision": g or None, "action": h or None}
                   for a, b, c, d, e, f, g, h in rows])

    async def detail(request: Request) -> Response:
        try:
            inc = _uuid(request.path_params["inc"])
        except ValueError as e:
            return err(str(e), 400)
        if not in_scope(inc):
            return err("no such incident", 404)
        i = R(f"SELECT phase,created,epoch,seq,coalesce(parent::text,'') FROM ctl.incident WHERE id={lit(inc)}::uuid")[0]
        rc = R(f"SELECT id,digest,decision,reason,issued,expires FROM ctl.receipt WHERE incident={lit(inc)}::uuid")
        ac = R(f"SELECT id,status,expires,coalesce(started::text,''),coalesce(finished::text,''),coalesce(observed::text,'{{}}') FROM ctl.action WHERE incident={lit(inc)}::uuid")
        tg = R("SELECT image,generation,state FROM ctl.target WHERE service='shop'")
        return js({"id": inc, "phase": i[0], "created": i[1], "epoch": int(i[2]), "events": int(i[3]), "parent": i[4] or None,
                   "receipt": ({"id": rc[0][0], "digest": rc[0][1], "decision": rc[0][2], "reason": rc[0][3], "issued": rc[0][4], "expires": rc[0][5]} if rc else None),
                   "action": ({"id": ac[0][0], "status": ac[0][1], "expires": ac[0][2], "started": ac[0][3] or None, "finished": ac[0][4] or None,
                               "observed": json.loads(ac[0][5])} if ac else None),
                   "target": {"generation": int(tg[0][1]), "state": tg[0][2]} if tg else None})

    async def pm(request: Request) -> Response:
        try:
            inc = _uuid(request.path_params["inc"])
        except ValueError as e:
            return err(str(e), 400)
        if not in_scope(inc):
            return err("no such incident", 404)
        return PlainTextResponse(postmortem.build(sql, inc), headers=HEADERS)

    async def stream(request: Request) -> Response:
        try:
            inc = _uuid(request.path_params["inc"])
            after = int(request.query_params.get("after", request.headers.get("last-event-id", "0")))
        except (ValueError, TypeError):
            return err("bad request", 400)
        if not in_scope(inc):
            return err("no such incident", 404)
        follow = request.query_params.get("follow", "1") != "0"

        async def gen():
            last, idle = max(after, 0), 0.0
            while True:
                rows = R(f"SELECT seq,at,kind,step,body::text FROM ctl.event WHERE incident={lit(inc)}::uuid AND seq>{last} ORDER BY seq LIMIT 200")
                for seq, at, kind, step, b in rows:
                    last = int(seq)
                    yield f"id: {seq}\nevent: event\ndata: {json.dumps({'seq': last, 'at': at, 'kind': kind, 'step': step, 'body': json.loads(b)})}\n\n"
                    idle = 0.0
                if not follow:
                    yield "event: end\ndata: {}\n\n"
                    return
                if await request.is_disconnected():
                    return
                await asyncio.sleep(poll_s)
                idle += poll_s
                if idle >= 15:
                    idle = 0.0
                    yield ": keepalive\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream", headers={**HEADERS, "X-Accel-Buffering": "no"})

    # ------------------------------------------------------------------ operator actions
    async def mutate(request: Request, fn) -> Response:
        if not token:
            return err("mutating calls are disabled: no NW_CONSOLE_TOKEN is configured", 403)
        if not authed(request):
            return err("missing or wrong bearer token", 401)
        try:
            d = await body(request)
            return js(fn(d))
        except ExecError as e:
            return err(str(e), 409)
        except (ValueError, json.JSONDecodeError) as e:
            return err(str(e), 400)

    async def approve(request: Request) -> Response:
        def go(d):
            inc = _uuid(request.path_params["inc"])
            if not in_scope(inc):
                raise ExecError("no such incident")
            ttl = int(d.get("ttl_s", 900))
            if not 30 <= ttl <= 3600:
                raise ValueError("ttl_s must be 30..3600")
            digest = d.get("digest")
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("digest must be the 64-hex receipt digest")
            a = executor_for_ops().approve(operator, scope_of_incident(inc), _uuid(d.get("key") or str(uuid.uuid4())), inc, _uuid(d.get("receipt", "")), digest, ttl)
            return {"action": a, "status": "AUTHORIZED"}
        return await mutate(request, go)

    async def revoke(request: Request) -> Response:
        def go(d):
            a = _uuid(request.path_params["act"])
            executor_for_ops().revoke(operator, scope_of_action(a), _uuid(d.get("key") or str(uuid.uuid4())), a)
            return {"action": a, "status": "REVOKED"}
        return await mutate(request, go)

    async def resolve(request: Request) -> Response:
        def go(d):
            note = d.get("note")
            if not isinstance(note, str) or not 3 <= len(note) <= 200:
                raise ValueError("note is required (3..200 chars): say what you checked")
            a = _uuid(request.path_params["act"])
            executor_for_ops().resolve_quarantine(operator, scope_of_action(a), a, note)
            return {"action": a, "status": "INVALIDATED"}
        return await mutate(request, go)

    async def execute(request: Request) -> Response:
        if executor is None:
            return err("no executor is attached to this console (run the executor as its own process)", 501)

        def go(d):
            a = _uuid(request.path_params["act"])
            return {**executor.execute(a), "runtime": "SIMULATED"}
        return await mutate(request, go)

    def executor_for_ops() -> Executor:
        return executor if executor is not None else Executor(sql, runtime=None, health=None)      # approve/revoke/resolve use no runtime

    routes = [Route("/", page), Route("/static/{name}", asset), Route("/api/config", config), Route("/api/incidents", incidents),
              Route("/api/incidents/{inc}", detail), Route("/api/incidents/{inc}/postmortem", pm), Route("/api/incidents/{inc}/stream", stream),
              Route("/api/incidents/{inc}/approve", approve, methods=["POST"]), Route("/api/actions/{act}/revoke", revoke, methods=["POST"]),
              Route("/api/actions/{act}/resolve", resolve, methods=["POST"]), Route("/api/actions/{act}/execute", execute, methods=["POST"])]
    return Starlette(routes=routes)


def main(argv: list[str] | None = None) -> int:
    """python -m nightwatch.console --operator <uuid> [--scope <uuid>] [--port 8765] [--demo-executor]   (reads .env like the other CLIs)"""
    import argparse
    import os
    ap = argparse.ArgumentParser(prog="nightwatch.console")
    ap.add_argument("--operator", required=True, help="the operator principal (ctl.principal_scope role 'operator')")
    ap.add_argument("--scope", default=None, help="optional: show only this scope; default shows every incident")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--demo-executor", action="store_true", help="attach a SIMULATED runtime so the Execute button works in a demo")
    a = ap.parse_args(argv)
    from nightwatch.agent.provider import load_dotenv
    from .replay.sqlio import PgSql
    load_dotenv()
    env = os.environ
    host, port, name, pw = env.get("NW_DB_HOST", "127.0.0.1"), env.get("NW_DB_PORT", "5432"), env.get("NW_DB_NAME", "nightwatch"), env["NW_ROLE_PASSWORD"]
    sql = PgSql(lambda role: f"postgresql://{role}:{pw}@{host}:{port}/{name}")
    ex = None
    if a.demo_executor:
        from .agent.loop import IMAGE_NAME  # noqa: F401
        from .executor import HealthResult, InMemoryRuntime
        cur = sql.run("nw_reader", "SELECT image,config FROM ctl.target WHERE service='shop'")[0]
        ex = Executor(sql, InMemoryRuntime({"shop": (cur[0], cur[1])}), type("AlwaysHealthy", (), {"check": lambda s, *x: HealthResult(True, {"simulated": True})})())
    import uvicorn
    print(f"NightWatch console: http://{a.host}:{a.port}  (token required: {bool(env.get('NW_CONSOLE_TOKEN'))}; Ctrl+C to stop)", flush=True)
    uvicorn.run(create_app(sql, token=env.get("NW_CONSOLE_TOKEN") or None, operator=a.operator, scope=a.scope, executor=ex), host=a.host, port=a.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
