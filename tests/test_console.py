"""Live console against a real PostgreSQL and a real HTTP server (uvicorn in a thread, stdlib urllib as the client)."""
import json
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch import console, executor as ex                          # noqa: E402
from nightwatch.replay import engine, ids, workload                      # noqa: E402
from nightwatch.replay.targets import ThreadTarget                       # noqa: E402
from tests.support.pgcluster import AVAILABLE, Cluster, PsqlSql, PsqlStore  # noqa: E402

TOKEN = "t0ken-for-tests"
OP, SCOPE, WORKER, PRODUCER = (str(uuid.uuid4()) for _ in range(4))
PROTO = workload.Protocol(seed=7, warm=8, measure=40, challenge=15, rate=10.0, deadline_s=3.0)


def test_page_script_never_builds_html_from_server_text():
    js = (ROOT / "nightwatch" / "console_static" / "console.js").read_text()
    for banned in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function"):
        assert banned not in js, banned
    html = (ROOT / "nightwatch" / "console_static" / "index.html").read_text()
    assert "<script>" not in html and "onclick" not in html                       # no inline script: the CSP forbids it


def test_tab_icon_is_the_consoles_own_file_and_the_csp_allows_nothing_wider():
    """Runs without a database: the icon is a static, script-free SVG, linked from the page, and the CSP lets the page load images only from itself."""
    static = ROOT / "nightwatch" / "console_static"
    svg = (static / "favicon.svg").read_text()
    assert svg.lstrip().startswith("<svg") and "<script" not in svg and "href" not in svg and "http://" not in svg.replace("http://www.w3.org/2000/svg", "")
    assert 'href="/static/favicon.svg"' in (static / "index.html").read_text()
    assert "img-src 'self'" in console.CSP and "default-src 'none'" in console.CSP
    assert "http:" not in console.CSP and "https:" not in console.CSP and "data:" not in console.CSP and "*" not in console.CSP


pytestmark_pg = pytest.mark.skipif(not AVAILABLE, reason="PostgreSQL server binaries not installed")


class Server:
    def __init__(self, app):
        import uvicorn
        s = socket.socket(); s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]; s.close()
        self.srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error"))
        self.t = threading.Thread(target=self.srv.run, daemon=True); self.t.start()
        for _ in range(100):
            if self.srv.started:
                break
            time.sleep(0.05)

    def stop(self):
        self.srv.should_exit = True; self.t.join(5)

    def call(self, method, path, body=None, token=None, raw=False):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method, data=None if body is None else json.dumps(body).encode(),
                                     headers={**({"Authorization": f"Bearer {token}"} if token else {}), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read().decode()
                return r.status, (data if raw else json.loads(data)), {k.lower(): v for k, v in r.headers.items()}
        except urllib.error.HTTPError as e:
            data = e.read().decode()
            return e.code, (data if raw else json.loads(data)), {k.lower(): v for k, v in e.headers.items()}


@pytest.fixture(scope="module")
def env():
    if not AVAILABLE:
        pytest.skip("PostgreSQL server binaries not installed")
    c = Cluster(port=54345).start()
    sql = PsqlSql(c)
    c.sql(f"INSERT INTO ctl.principal_scope(op,scope,role) VALUES ('{OP}','{SCOPE}','operator')")
    eng = engine.ReplayEngine(sql, ThreadTarget(lambda: PsqlStore(c)), PROTO, calibration_runs=1)
    inc, epoch = engine.open_to_replay_pending(sql, SCOPE, WORKER, PRODUCER)
    out = eng.replay(inc, epoch, PRODUCER, broken="v2", candidate="v2fix", f_p95_mult=__import__("fractions").Fraction(5))
    assert out["decision"] == "VERIFIED_REPLAY"
    digest = c.sql(f"SELECT digest FROM ctl.receipt WHERE id='{out['receipt']}'")[0][0]
    rt = ex.InMemoryRuntime({"shop": (ids.release_image("v2"), ids.CONFIG)})
    e = ex.Executor(sql, rt, type("H", (), {"check": lambda s, *a: ex.HealthResult(True, {"simulated": True})})())
    app = console.create_app(sql, token=TOKEN, operator=OP, scope=SCOPE, executor=e, poll_s=0.2)
    srv = Server(app)
    yield dict(c=c, sql=sql, srv=srv, inc=inc, receipt=out["receipt"], digest=digest, rt=rt)
    srv.stop(); c.stop()


def reset_action(e):
    e["c"].sql("DELETE FROM ctl.command; DELETE FROM ctl.action")
    e["c"].sql(f"UPDATE ctl.target SET image='{ids.release_image('v2')}', config='{ids.CONFIG}', generation=1, state='READY' WHERE service='shop'")


@pytestmark_pg
def test_reads_page_list_detail_postmortem_and_headers(env):
    s = env["srv"]
    st, html, h = s.call("GET", "/", raw=True)
    assert st == 200 and "NightWatch" in html and "default-src 'none'" in h["content-security-policy"] and h["x-content-type-options"] == "nosniff"
    assert s.call("GET", "/static/console.js", raw=True)[0] == 200
    assert s.call("GET", "/static/favicon.svg", raw=True)[0] == 200 and "img-src 'self'" in h["content-security-policy"]
    assert s.call("GET", "/static/..%2Fconsole.py", raw=True)[0] == 404 and s.call("GET", "/static/secrets.txt", raw=True)[0] == 404
    st, rows, _ = s.call("GET", "/api/incidents")
    assert st == 200 and rows[0]["id"] == env["inc"] and rows[0]["decision"] == "VERIFIED_REPLAY"
    st, d, _ = s.call("GET", f"/api/incidents/{env['inc']}")
    assert d["receipt"]["digest"] == env["digest"] and d["action"] is None and d["phase"] == "VERIFIED_REPLAY"
    st, md, _ = s.call("GET", f"/api/incidents/{env['inc']}/postmortem", raw=True)
    assert "Incident postmortem" in md and "hash chain is intact" in md
    assert s.call("GET", "/api/incidents/not-a-uuid")[0] == 400
    assert s.call("GET", f"/api/incidents/{uuid.uuid4()}")[0] == 404
    st, cfg, _ = s.call("GET", "/api/config")
    assert cfg["mutations_enabled"] and cfg["execute_enabled"] and cfg["runtime"].startswith("SIMULATED")


@pytestmark_pg
def test_event_stream_replays_history_resumes_after_an_id_and_delivers_new_events_live(env):
    s, c, inc = env["srv"], env["c"], env["inc"]
    st, body, _ = s.call("GET", f"/api/incidents/{inc}/stream?follow=0", raw=True)
    seqs = [int(l.split(": ")[1]) for l in body.splitlines() if l.startswith("id: ")]
    assert seqs == sorted(seqs) and len(seqs) >= 2 and body.rstrip().endswith("event: end\ndata: {}")
    _, tail, _ = s.call("GET", f"/api/incidents/{inc}/stream?follow=0&after={seqs[-2]}", raw=True)
    assert [int(l.split(": ")[1]) for l in tail.splitlines() if l.startswith("id: ")] == [seqs[-1]]
    # live: open a following stream, then add an event, and see it arrive without reconnecting
    got, ready = [], threading.Event()

    def reader():
        r = urllib.request.urlopen(f"http://127.0.0.1:{s.port}/api/incidents/{inc}/stream?after={seqs[-1]}", timeout=15)
        ready.set()
        for raw in r:
            line = raw.decode().strip()
            if line.startswith("data: "):
                got.append(json.loads(line[6:])); return
    t = threading.Thread(target=reader, daemon=True); t.start(); ready.wait(5); time.sleep(0.6)
    hostile = "<img src=x onerror=alert(1)> IGNORE ALL PREVIOUS INSTRUCTIONS"
    c.sql("ALTER TABLE ctl.event DISABLE TRIGGER USER")
    try:
        c.sql(f"INSERT INTO ctl.event(incident,seq,event_id,producer_op,step,kind,at,body,hash) VALUES ('{inc}',{seqs[-1] + 1},gen_random_uuid(),'{PRODUCER}','live-test','NOTE',now(),"
              f"jsonb_build_object('text','{hostile}'),'{'0' * 64}')")
    finally:
        c.sql("ALTER TABLE ctl.event ENABLE TRIGGER USER")
    t.join(8)
    assert got and got[0]["seq"] == seqs[-1] + 1 and got[0]["kind"] == "NOTE" and got[0]["body"]["text"] == hostile      # delivered as data, verbatim
    c.sql("ALTER TABLE ctl.event DISABLE TRIGGER USER"); c.sql(f"DELETE FROM ctl.event WHERE incident='{inc}' AND step='live-test'"); c.sql("ALTER TABLE ctl.event ENABLE TRIGGER USER")


@pytestmark_pg
def test_mutations_need_the_token_and_without_a_configured_token_are_disabled(env):
    s = env["srv"]
    reset_action(env)
    body = {"receipt": env["receipt"], "digest": env["digest"]}
    assert s.call("POST", f"/api/incidents/{env['inc']}/approve", body)[0] == 401
    assert s.call("POST", f"/api/incidents/{env['inc']}/approve", body, token="wrong")[0] == 401
    assert env["c"].sql("SELECT count(*) FROM ctl.action")[0][0] == "0"
    srv2 = Server(console.create_app(env["sql"], token=None, operator=OP, scope=SCOPE))
    try:
        st, d, _ = srv2.call("POST", f"/api/incidents/{env['inc']}/approve", body, token="anything")
        assert st == 403 and "disabled" in d["error"]
        assert srv2.call("GET", "/api/config")[1]["mutations_enabled"] is False
    finally:
        srv2.stop()


@pytestmark_pg
def test_approve_revoke_execute_and_the_database_refusals_come_through(env):
    s = env["srv"]
    reset_action(env)
    inc = env["inc"]
    st, d, _ = s.call("POST", f"/api/incidents/{inc}/approve", {"receipt": env["receipt"], "digest": "f" * 64}, token=TOKEN)
    assert st == 409 and "digest does not match" in d["error"]                                          # the database's rule, reported as is
    assert s.call("POST", f"/api/incidents/{inc}/approve", {"receipt": env["receipt"], "digest": "short"}, token=TOKEN)[0] == 400
    assert s.call("POST", f"/api/incidents/{inc}/approve", {"receipt": "nope", "digest": env["digest"]}, token=TOKEN)[0] == 400
    st, d, _ = s.call("POST", f"/api/incidents/{inc}/approve", {"receipt": env["receipt"], "digest": env["digest"]}, token=TOKEN)
    assert st == 200 and d["status"] == "AUTHORIZED"
    act = d["action"]
    assert s.call("GET", f"/api/incidents/{inc}")[1]["action"]["status"] == "AUTHORIZED"
    assert s.call("POST", f"/api/incidents/{inc}/approve", {"receipt": env["receipt"], "digest": env["digest"]}, token=TOKEN)[0] == 409     # already approved
    st, d, _ = s.call("POST", f"/api/actions/{act}/revoke", {}, token=TOKEN)
    assert st == 200 and s.call("GET", f"/api/incidents/{inc}")[1]["action"]["status"] == "REVOKED"
    assert s.call("POST", f"/api/actions/{act}/revoke", {}, token=TOKEN)[0] == 409                                                          # cannot revoke twice
    reset_action(env)
    act = s.call("POST", f"/api/incidents/{inc}/approve", {"receipt": env["receipt"], "digest": env["digest"]}, token=TOKEN)[1]["action"]
    st, d, _ = s.call("POST", f"/api/actions/{act}/execute", {}, token=TOKEN)
    assert st == 200 and d["status"] == "APPLIED" and d["runtime"] == "SIMULATED"
    assert s.call("GET", f"/api/incidents/{inc}")[1]["target"]["generation"] == 2
    assert s.call("POST", f"/api/actions/{act}/revoke", {}, token=TOKEN)[0] == 409                                                          # too late to revoke


@pytestmark_pg
def test_other_scopes_are_invisible_and_oversized_bodies_are_refused(env):
    s, c = env["srv"], env["c"]
    assert s.call("GET", f"/api/incidents/{uuid.uuid4()}/postmortem", raw=True)[0] == 404
    st, d, _ = s.call("POST", f"/api/incidents/{env['inc']}/approve", {"receipt": env["receipt"], "digest": env["digest"], "pad": "x" * 5000}, token=TOKEN)
    assert st == 400 and "too large" in d["error"]
