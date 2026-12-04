"""Postmortem generator on real incidents: a verified fix that was applied, a refused candidate, an escalation, and a tampered log."""
import sys
import uuid
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch import executor as ex, postmortem                      # noqa: E402
from nightwatch.agent.loop import Agent                                 # noqa: E402
from nightwatch.agent.provider import FakeProvider                      # noqa: E402
from nightwatch.replay import engine, ids, workload                     # noqa: E402
from nightwatch.replay.targets import ThreadTarget                      # noqa: E402
from tests.support import live                                          # noqa: E402
from tests.support.pgcluster import AVAILABLE, Cluster, PsqlSql, PsqlStore  # noqa: E402

pytestmark = pytest.mark.skipif(not AVAILABLE, reason="PostgreSQL server binaries not installed")
PROTO = workload.Protocol(seed=7, warm=8, measure=40, challenge=15, rate=10.0, deadline_s=3.0)
OP = str(uuid.uuid4())


@pytest.fixture(scope="module")
def env():
    c = Cluster(port=54342).start()
    yield c, PsqlSql(c), engine.ReplayEngine(PsqlSql(c), ThreadTarget(lambda: PsqlStore(c)), PROTO, calibration_runs=1)
    c.stop()


def investigate(env, mode, provider=None, with_engine=False, scope=None):
    c, sql, eng = env
    live.reset(c)
    live.seed(c, mode)
    scope = scope or str(uuid.uuid4())
    a = Agent(sql, provider or FakeProvider(), eng if with_engine else None, live.LIVE_RUN, scope=scope, bucket_s=1, baseline_s=60, window_s=60,
              replay_kwargs={"f_p95_mult": Fraction(5)})
    return a.investigate(live.NOW), scope


def test_report_for_a_pending_candidate_shows_hypotheses_work_and_an_intact_log(env):
    out, _ = investigate(env, "v2")
    md = postmortem.build(env[1], out["incident"])
    assert "Outcome:** REPLAY_PENDING" in md
    assert "all " in md and "hash chain is intact" in md
    for cat in ("bad_deploy", "config_error", "slow_dependency", "retry_amplification"):
        assert cat in md
    assert "eliminated" in md and "survives" in md                                      # one survivor, three eliminated
    assert md.count("| survives |") == 1 and md.count("| eliminated |") == 3
    assert "probe calls: 8 slot(s) used, 8 returned" in md and "model calls: 2 slot(s)" in md
    assert "Candidate chosen: **v1r** to replace **v2**" in md
    assert "No verifier decision exists" in md and "No approval was requested" in md
    assert md == postmortem.build(env[1], out["incident"])                                # deterministic


def test_report_for_an_escalation_says_why_and_claims_no_fix(env):
    out, _ = investigate(env, "slow")
    md = postmortem.build(env[1], out["incident"])
    assert "Outcome:** ESCALATED" in md and "Escalated. Reason recorded:" in md and "no_unique_supported_hypothesis" in md
    assert "Candidate chosen" not in md and "Verifier decision" not in md


def test_report_for_a_refused_candidate_names_the_failed_rule_and_the_arms(env):
    out, _ = investigate(env, "v2", with_engine=True)                                     # first candidate is the rollback v1r: harmful, refused
    assert out["decision"] == "REFUSED"
    md = postmortem.build(env[1], out["incident"])
    assert "Verifier decision: REFUSED" in md
    assert "B (broken release)" in md and "F (candidate fix)" in md and "v1r" in md
    assert "Business mismatch recorded" in md
    assert "not_modelled" in md                                                           # the fidelity limit is carried into the report


def test_report_for_an_applied_fix_includes_the_operator_action(env):
    c, sql, eng = env
    scope = str(uuid.uuid4())
    live.reset(c)
    live.seed(c, "v2")
    c.sql(f"INSERT INTO ctl.principal_scope(op,scope,role) VALUES ('{OP}','{scope}','operator') ON CONFLICT DO NOTHING")
    a = Agent(sql, FakeProvider(), eng, live.LIVE_RUN, scope=scope, bucket_s=1, baseline_s=60, window_s=60, replay_kwargs={"f_p95_mult": Fraction(5)})
    rounds = a.investigate_until_resolved(live.NOW)                                       # rollback refused, then the real fix verified
    assert [r["decision"] for r in rounds] == ["REFUSED", "VERIFIED_REPLAY"]
    last = rounds[-1]
    digest = c.sql(f"SELECT digest FROM ctl.receipt WHERE id='{last['receipt']}'")[0][0]
    x = ex.Executor(sql, ex.InMemoryRuntime({"shop": (ids.release_image("v2"), ids.CONFIG)}), type("H", (), {"check": lambda s, *a: ex.HealthResult(True, {})})())
    aid = x.approve(OP, scope, str(uuid.uuid4()), last["incident"], last["receipt"], digest)
    assert x.execute(aid)["status"] == "APPLIED"
    md = postmortem.build(sql, last["incident"])
    assert "Verifier decision: VERIFIED_REPLAY" in md and "**APPLIED**" in md and OP in md
    assert "Follow-up to:" in md                                                          # the child incident points back at the refused one
    child = postmortem.build(sql, rounds[0]["incident"])
    assert "Verifier decision: REFUSED" in child and "Follow-up to" not in child


def test_a_tampered_event_is_reported_as_a_broken_log(env):
    out, _ = investigate(env, "v2")
    c = env[0]
    c.sql("ALTER TABLE ctl.event DISABLE TRIGGER USER")
    try:
        c.sql(f"UPDATE ctl.event SET body = body || '{{\"x\":1}}'::jsonb WHERE incident='{out['incident']}' AND kind='LOCALIZED'")
    finally:
        c.sql("ALTER TABLE ctl.event ENABLE TRIGGER USER")
    md = postmortem.build(env[1], out["incident"])
    assert "Log integrity: BROKEN" in md and "Do not rely on this report" in md
    with pytest.raises(KeyError):
        postmortem.build(env[1], str(uuid.uuid4()))
