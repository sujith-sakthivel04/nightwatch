"""End-to-end: real PostgreSQL (master schema), real HTTP, three isolated arms, ledger join, atomic receipt.
Protocol is scaled down (40 measured offers) so the suite stays fast; thresholds are the real ones except where noted."""
import sys
import uuid
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch.replay import engine, workload                       # noqa: E402
from nightwatch.replay.targets import ThreadTarget                   # noqa: E402
from tests.support.pgcluster import AVAILABLE, Cluster, PsqlSql, PsqlStore  # noqa: E402

pytestmark = pytest.mark.skipif(not AVAILABLE, reason="PostgreSQL server binaries not installed")
PROTO = workload.Protocol(seed=7, warm=8, measure=40, challenge=15, rate=10.0, deadline_s=3.0)
SCOPE, WORKER, PRODUCER = (str(uuid.uuid4()) for _ in range(3))


@pytest.fixture(scope="module")
def env():
    c = Cluster(port=54332).start()
    sql = PsqlSql(c)
    yield c, sql, engine.ReplayEngine(sql, ThreadTarget(lambda: PsqlStore(c)), PROTO, calibration_runs=1)
    c.stop()


def run_replay(env, broken, candidate, **kw):
    c, sql, eng = env
    inc, epoch = engine.open_to_replay_pending(sql, SCOPE, WORKER, PRODUCER)
    out = eng.replay(inc, epoch, PRODUCER, broken=broken, candidate=candidate, f_p95_mult=Fraction(5), **kw)
    return inc, out


def test_genuine_fix_is_verified_and_receipt_is_atomic(env):
    c, sql, _ = env
    inc, out = run_replay(env, "v2", "v2fix")
    assert out["decision"] == "VERIFIED_REPLAY", out
    ev = out["evidence"]
    assert ev["arms"]["B"]["failed"] >= 2 and ev["arms"]["C"]["failed"] >= 2 and ev["arms"]["F"]["failed"] == 0
    assert all(ev["arms"][a]["discrepancies"] == 0 for a in "BCF")        # even broken arms never mischarge: they crash instead
    rows = c.sql(f"SELECT phase FROM ctl.incident WHERE id='{inc}'")
    assert rows == [("VERIFIED_REPLAY",)]
    assert c.sql(f"SELECT decision FROM ctl.receipt WHERE incident='{inc}'") == [("VERIFIED_REPLAY",)]
    assert c.sql(f"SELECT count(*) FROM ctl.manifest m JOIN ctl.arm a USING (run) JOIN ctl.experiment e ON e.id=a.exp WHERE e.incident='{inc}'") == [("12",)]
    assert c.sql(f"SELECT count(*) FROM ctl.arm a JOIN ctl.experiment e ON e.id=a.exp WHERE e.incident='{inc}' AND a.state='CLOSED'") == [("3",)]
    # evidence must be reproducible from the durable rows, not just asserted: recompute each arm's p95 from eval.attempt
    from nightwatch.replay.driver import p95_nearest_rank
    for label in "BCF":
        run = c.sql(f"SELECT a.run FROM ctl.arm a JOIN ctl.experiment e ON e.id=a.exp WHERE e.incident='{inc}' AND a.label='{label}'")[0][0]
        us = [int(x[0]) for x in c.sql(f"SELECT t.elapsed_us FROM eval.attempt t JOIN eval.offer o USING (run,slot) WHERE t.run='{run}' AND o.phase='MEASURE'")]
        assert len(us) == PROTO.measure and p95_nearest_rank(us) == ev["arms"][label]["p95_us"] > 0
        assert c.sql(f"SELECT payload->>'p95_us' FROM ctl.manifest WHERE run='{run}' AND kind='DRIVER'") == [(str(ev["arms"][label]["p95_us"]),)]


def test_green_http_rollback_is_refused_with_the_exact_mischarged_basket(env):
    """The headline demo. Every HTTP response from the rollback release is 200; the books disagree with the oracle."""
    c, _, _ = env
    inc, out = run_replay(env, "v2", "v1r")
    assert out["decision"] == "REFUSED" and out["reason"] == "BUSINESS_MISMATCH", out
    m = out["mismatch"]
    assert m["check"] == "charge_amount_mismatch" and m["expected"] != m["actual"]
    f = out["evidence"]["arms"]["F"]
    assert f["failed"] == 0, "F looks perfect to HTTP-level monitoring"
    assert f["discrepancies"] >= 1
    frun = c.sql(f"SELECT a.run FROM ctl.arm a JOIN ctl.experiment e ON e.id=a.exp WHERE e.incident='{inc}' AND a.label='F'")[0][0]
    assert int(c.sql(f"SELECT payload->>'discrepancies' FROM ctl.manifest WHERE run='{frun}' AND kind='LEDGER'")[0][0]) == f["discrepancies"]
    # the mismatching request really is in the database with the wrong amount
    got = c.sql(f"SELECT ch.amount FROM shop.charge ch JOIN ctl.arm a ON a.run=ch.run JOIN ctl.experiment e ON e.id=a.exp "
                f"WHERE e.incident='{inc}' AND a.label='F' AND ch.req='{m['req']}'")
    assert int(got[0][0]) == m["actual"]


def test_missing_manifest_can_never_yield_a_verified_replay(env):
    c, _, _ = env
    inc, out = run_replay(env, "v2", "v2fix", skip_manifest="TELEMETRY")
    assert out["decision"] == "INCONCLUSIVE" and out["reason"] == "INCOMPLETE_CLOSURE", out
    assert c.sql(f"SELECT a.state FROM ctl.arm a JOIN ctl.experiment e ON e.id=a.exp WHERE e.incident='{inc}' AND a.label='F'") == [("CLOSING",)]


def test_uninjured_controls_are_inconclusive_not_verified(env):
    """If the 'broken' release is actually healthy there is nothing to recover from."""
    c, sql, eng = env
    c.sql("UPDATE ctl.target SET image=encode(sha256(convert_to('shoplite:healthy','UTF8')),'hex') WHERE service='shop'")
    try:
        inc, out = run_replay(env, "healthy", "v2fix")
    finally:
        c.sql("UPDATE ctl.target SET image=encode(sha256(convert_to('shoplite:v2','UTF8')),'hex') WHERE service='shop'")
    assert out["decision"] == "INCONCLUSIVE" and out["reason"] == "CONTROL_NOT_INJURED", out


def test_arm_that_crashes_before_closing_is_inconclusive(env):
    c, _, _ = env
    inc, out = run_replay(env, "v2", "v2fix", skip_arm="F")
    assert out["decision"] == "INCONCLUSIVE", out
    assert c.sql(f"SELECT a.state FROM ctl.arm a JOIN ctl.experiment e ON e.id=a.exp WHERE e.incident='{inc}' AND a.label='F'") == [("FAILED",)]


def test_cli_runs_a_whole_replay_and_prints_the_receipt(env, capsys):
    import json
    from nightwatch.replay import cli
    c, sql, eng = env
    rc = cli.main(["--candidate", "v1r", "--warm", "6", "--measure", "30", "--rate", "10", "--challenge", "15", "--calibration-runs", "1"], sql=sql, target=eng.target)
    txt = capsys.readouterr().out          # in-thread targets also log JSON lines to stdout; the receipt is the indented block
    out = json.loads(txt[txt.index("{\n  \""):])
    assert rc == 0 and out["incident"]
    assert out["decision"] == "REFUSED" and out["reason"] == "BUSINESS_MISMATCH", out      # the challenge set catches it even in a tiny run

