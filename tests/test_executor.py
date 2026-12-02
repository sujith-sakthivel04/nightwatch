"""Remediation executor on a real PostgreSQL: approval binding, stale receipts, revoke, rollback, quarantine, crash recovery,
policy and concurrency. One real replay (v2 -> v2fix, VERIFIED) and one refused replay (v2 -> v1r) are made once per module; every test
then resets the target and the action tables, so tests are independent."""
import sys
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, time, timezone
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch import executor as ex                                   # noqa: E402
from nightwatch.replay import engine, ids, workload                      # noqa: E402
from nightwatch.replay.targets import ThreadTarget                       # noqa: E402
from tests.support.pgcluster import AVAILABLE, Cluster, PsqlSql, PsqlStore, SqlError  # noqa: E402

pytestmark = pytest.mark.skipif(not AVAILABLE, reason="PostgreSQL server binaries not installed")
PROTO = workload.Protocol(seed=7, warm=8, measure=40, challenge=15, rate=10.0, deadline_s=3.0)
SCOPE, WORKER, PRODUCER, OP, VIEWER = (str(uuid.uuid4()) for _ in range(5))
V2, V2FIX, V1R, CFG = ids.release_image("v2"), ids.release_image("v2fix"), ids.release_image("v1r"), ids.CONFIG


@dataclass
class Env:
    c: Cluster
    sql: PsqlSql
    eng: engine.ReplayEngine
    good: dict       # receipt/incident/digest of the VERIFIED replay
    bad: dict        # same for the REFUSED replay
    g0: int


def _replay(sql, eng, candidate):
    inc, epoch = engine.open_to_replay_pending(sql, SCOPE, WORKER, PRODUCER)
    out = eng.replay(inc, epoch, PRODUCER, broken="v2", candidate=candidate, f_p95_mult=Fraction(5))
    return inc, out


@pytest.fixture(scope="module")
def env():
    c = Cluster(port=54340).start()
    sql = PsqlSql(c)
    eng = engine.ReplayEngine(sql, ThreadTarget(lambda: PsqlStore(c)), PROTO, calibration_runs=1)
    c.sql(f"INSERT INTO ctl.principal_scope(op,scope,role) VALUES ('{OP}','{SCOPE}','operator'),('{VIEWER}','{SCOPE}','viewer')")
    good, bad = {}, {}
    for d, cand in ((good, "v2fix"), (bad, "v1r")):
        inc, out = _replay(sql, eng, cand)
        d.update(inc=inc, receipt=out["receipt"], decision=out["decision"],
                 digest=c.sql(f"SELECT digest FROM ctl.receipt WHERE id='{out['receipt']}'")[0][0])
    assert good["decision"] == "VERIFIED_REPLAY" and bad["decision"] == "REFUSED"
    g0 = int(c.sql("SELECT generation FROM ctl.target WHERE service='shop'")[0][0])
    yield Env(c, sql, eng, good, bad, g0)
    c.stop()


def reset(e: Env):
    e.c.sql("DELETE FROM ctl.command; DELETE FROM ctl.action")
    e.c.sql(f"UPDATE ctl.target SET image='{V2}', config='{CFG}', generation={e.g0}, state='READY' WHERE service='shop'")


class Fake:
    def __init__(self, ok=True): self.ok, self.calls = ok, 0
    def check(self, service, image, config):
        self.calls += 1
        return ex.HealthResult(self.ok, {"fake": True})


class FailsToRevert(ex.InMemoryRuntime):
    def deploy(self, service, image, config):
        if image == V2:
            raise RuntimeError("orchestrator refused the rollback")
        super().deploy(service, image, config)


def make(e: Env, health=None, runtime=None, policy=None):
    rt = runtime or ex.InMemoryRuntime({"shop": (V2, CFG)})
    x = ex.Executor(e.sql, rt, health or Fake(), policy or ex.Policy())
    return x, rt


def approve(e, x, ttl_s=900, key=None, who=OP, digest=None):
    g = e.good
    return x.approve(who, SCOPE, key or str(uuid.uuid4()), g["inc"], g["receipt"], digest or g["digest"], ttl_s)


def row(e, q):
    return e.c.sql(q)[0]


def target(e):
    img, gen, state = row(e, "SELECT image,generation,state FROM ctl.target WHERE service='shop'")
    return img, int(gen), state


def astatus(e, a):
    return row(e, f"SELECT status FROM ctl.action WHERE id='{a}'")[0]


# ---------------------------------------------------------------------------------------------- happy path
def test_verified_fix_is_approved_applied_and_the_target_moves_by_compare_and_swap(env):
    reset(env)
    x, rt = make(env)
    a = approve(env, x)
    assert astatus(env, a) == "AUTHORIZED" and target(env) == (V2, env.g0, "READY")          # approval alone changes nothing
    r = x.execute(a)
    assert r["status"] == "APPLIED" and r["started"]
    assert target(env) == (V2FIX, env.g0 + 1, "READY")
    assert rt.current("shop") == (V2FIX, CFG) and rt.log == [("deploy", "shop", "v2fix")]


# ---------------------------------------------------------------------------------------------- approval rules
def test_approval_must_present_the_receipt_digest(env):
    reset(env)
    x, _ = make(env)
    with pytest.raises(ex.ExecError, match="digest does not match"):
        approve(env, x, digest="f" * 64)


def test_a_refused_receipt_can_never_be_approved(env):
    reset(env)
    x, _ = make(env)
    with pytest.raises(ex.ExecError, match="only a VERIFIED_REPLAY"):
        x.approve(OP, SCOPE, str(uuid.uuid4()), env.bad["inc"], env.bad["receipt"], env.bad["digest"])


def test_viewers_agents_and_executors_cannot_approve(env):
    reset(env)
    x, _ = make(env)
    with pytest.raises(ex.ExecError, match="not an operator"):
        approve(env, x, who=VIEWER)
    q = (f"SELECT ctl.approve_action('{OP}','{SCOPE}','{uuid.uuid4()}','{env.good['inc']}','{env.good['receipt']}','{env.good['digest']}',interval '5 min')")
    for role in ("nw_agent", "nw_executor", "nw_runner", "nw_reader"):
        with pytest.raises(SqlError, match="permission denied"):
            env.sql.run(role, q)


def test_operators_cannot_start_or_finish_actions(env):
    reset(env)
    x, _ = make(env)
    a = approve(env, x)
    for q in (f"SELECT * FROM ctl.start_action('{a}',5)", f"SELECT ctl.finish_action('{a}','APPLIED','{{}}')"):
        with pytest.raises(SqlError, match="permission denied"):
            env.sql.run("nw_operator", q)


def test_double_approval_is_refused_and_a_retry_with_the_same_key_is_idempotent(env):
    reset(env)
    x, _ = make(env)
    k = str(uuid.uuid4())
    a1 = approve(env, x, key=k)
    assert approve(env, x, key=k) == a1                                                    # same key, same intent: same action
    with pytest.raises(ex.ExecError, match="already approved|already active|idempotency"):
        approve(env, x)                                                                    # new key, same receipt
    with pytest.raises(ex.ExecError, match="idempotency key reused"):
        approve(env, x, key=k, digest="e" * 64)                                            # same key, different intent
    assert int(row(env, "SELECT count(*) FROM ctl.action")[0]) == 1


def test_a_stale_receipt_cannot_be_approved_after_the_target_moved(env):
    reset(env)
    env.c.sql("UPDATE ctl.target SET generation=generation+1 WHERE service='shop'")         # someone else changed the target
    x, _ = make(env)
    with pytest.raises(ex.ExecError, match="stale receipt"):
        approve(env, x)


def test_a_target_that_moves_after_approval_invalidates_the_action_before_anything_is_touched(env):
    reset(env)
    x, rt = make(env)
    a = approve(env, x)
    env.c.sql("UPDATE ctl.target SET generation=generation+1 WHERE service='shop'")
    r = x.execute(a)
    assert r["status"] == "INVALIDATED" and not r["started"] and rt.log == []


# ---------------------------------------------------------------------------------------------- revoke and expiry
def test_revoke_before_start_stops_the_action_and_after_start_is_refused(env):
    reset(env)
    x, rt = make(env)
    a = approve(env, x)
    x.revoke(OP, SCOPE, str(uuid.uuid4()), a)
    r = x.execute(a)
    assert r == {"status": "REVOKED", "started": False} and rt.log == [] and target(env) == (V2, env.g0, "READY")
    reset(env)
    a2 = approve(env, x)
    assert x.execute(a2)["status"] == "APPLIED"
    with pytest.raises(ex.ExecError, match="cannot revoke"):
        x.revoke(OP, SCOPE, str(uuid.uuid4()), a2)


def test_an_expired_approval_never_starts(env):
    reset(env)
    x, rt = make(env)
    a = approve(env, x, ttl_s=1)
    import time as t
    t.sleep(1.3)
    r = x.execute(a)
    assert r["status"] == "EXPIRED" and not r["started"] and rt.log == []


# ---------------------------------------------------------------------------------------------- failure handling
def test_an_unhealthy_candidate_is_rolled_back_and_the_target_does_not_move(env):
    reset(env)
    h = Fake(ok=False)
    x, rt = make(env, health=h)
    a = approve(env, x)
    r = x.execute(a)
    assert r["status"] == "INVALIDATED" and r["reverted"]
    assert rt.current("shop") == (V2, CFG) and [l[2] for l in rt.log] == ["v2fix", "v2"]
    assert target(env) == (V2, env.g0, "READY")                                           # record never claimed the failed release
    assert '"reverted": true' in row(env, f"SELECT observed::text FROM ctl.action WHERE id='{a}'")[0]


def test_if_the_rollback_cannot_be_proven_the_target_is_quarantined_and_blocks_further_action(env):
    reset(env)
    x, _ = make(env, health=Fake(ok=False), runtime=FailsToRevert({"shop": (V2, CFG)}))
    a = approve(env, x)
    r = x.execute(a)
    assert r["status"] == "QUARANTINED" and not r["reverted"]
    assert target(env)[2] == "QUARANTINED"
    with pytest.raises(ex.ExecError, match="stale receipt"):                              # fail closed: nothing new can be approved
        approve(env, x)
    x.resolve_quarantine(OP, SCOPE, a, "checked the cluster by hand, v2 is serving")
    assert target(env)[2] == "READY" and astatus(env, a) == "INVALIDATED"
    with pytest.raises(ex.ExecError, match="already approved"):                             # one approval per receipt, ever
        approve(env, x)


def test_a_deploy_error_is_treated_like_an_unhealthy_candidate(env):
    reset(env)

    class Boom(ex.InMemoryRuntime):
        def deploy(self, service, image, config):
            if image == V2FIX:
                raise RuntimeError("image pull failed")
            super().deploy(service, image, config)
    x, rt = make(env, runtime=Boom({"shop": (V2, CFG)}))
    r = x.execute(approve(env, x))
    assert r["status"] == "INVALIDATED" and r["reverted"] and rt.current("shop") == (V2, CFG)


# ---------------------------------------------------------------------------------------------- policy
def test_policy_blocks_unlisted_services_and_freeze_windows_without_starting(env):
    reset(env)
    noon = lambda: datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)                        # noqa: E731
    x, rt = make(env, policy=ex.Policy(freeze=((time(11, 0), time(13, 0)),)))
    x.now = noon
    a = approve(env, x)
    r = x.execute(a)
    assert not r["started"] and "freeze" in r["blocked_by_policy"] and astatus(env, a) == "AUTHORIZED" and rt.log == []
    x2, _ = make(env, policy=ex.Policy(services=frozenset({"other"})))
    assert "allowlist" in x2.execute(a)["blocked_by_policy"]
    x3, rt3 = make(env, policy=ex.Policy(freeze=((time(23, 0), time(2, 0)),)))             # wraps midnight; noon is outside it
    x3.now = noon
    assert x3.execute(a)["status"] == "APPLIED"


def test_the_database_enforces_the_hourly_action_limit(env):
    reset(env)
    x, rt = make(env, policy=ex.Policy(max_per_hour=0))
    a = approve(env, x)
    with pytest.raises(ex.ExecError, match="rate limit"):
        x.execute(a)
    assert astatus(env, a) == "AUTHORIZED" and rt.log == []


# ---------------------------------------------------------------------------------------------- crash recovery and concurrency
def _start_only(env, a):
    return env.sql.run("nw_executor", f"SELECT * FROM ctl.start_action('{a}',5)")


def test_crash_after_a_completed_deploy_is_reconciled_to_applied_after_a_health_check(env):
    reset(env)
    x, _ = make(env)
    a = approve(env, x)
    _start_only(env, a)                                                                      # executor died here, runtime already on v2fix
    x2, _ = make(env, runtime=ex.InMemoryRuntime({"shop": (V2FIX, CFG)}))
    out = x2.reconcile()
    assert [o["status"] for o in out] == ["APPLIED"] and target(env) == (V2FIX, env.g0 + 1, "READY")


def test_crash_before_the_deploy_is_reconciled_to_reverted_and_nothing_is_claimed(env):
    reset(env)
    x, _ = make(env)
    a = approve(env, x)
    _start_only(env, a)                                                                      # runtime still on the previous release
    out = make(env)[0].reconcile()
    assert [o["status"] for o in out] == ["INVALIDATED"] and target(env) == (V2, env.g0, "READY")


def test_crash_leaving_an_unknown_release_quarantines(env):
    reset(env)
    x, _ = make(env)
    a = approve(env, x)
    _start_only(env, a)
    out = make(env, runtime=ex.InMemoryRuntime({"shop": (V1R, CFG)}))[0].reconcile()
    assert [o["status"] for o in out] == ["QUARANTINED"] and target(env)[2] == "QUARANTINED"


def test_two_executors_racing_for_one_action_start_it_exactly_once(env):
    reset(env)
    x, _ = make(env)
    a = approve(env, x)
    results = []

    def go():
        try:
            results.append(("ok", len(env.sql.run("nw_executor", f"SELECT * FROM ctl.start_action('{a}',5)"))))
        except SqlError as e:
            results.append(("refused", str(e)))
    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(r[0] for r in results) == ["ok", "refused"], results
    assert [r for r in results if r[0] == "ok"][0][1] == 1


# ---------------------------------------------------------------------------------------------- the real post-apply check
def test_canary_passes_a_genuine_fix_and_fails_a_harmful_release(env):
    c = ex.CanaryHealth(env.eng)
    assert c.check("shop", V2FIX, CFG).ok
    bad = c.check("shop", V1R, CFG)
    assert not bad.ok and bad.detail["ledger_discrepancies"] > 0


def test_end_to_end_with_the_real_canary_as_the_post_apply_check(env):
    reset(env)
    x, rt = make(env, health=ex.CanaryHealth(env.eng))
    r = x.execute(approve(env, x))
    assert r["status"] == "APPLIED" and r["health"]["canary"] and r["health"]["failed"] == 0
    assert target(env) == (V2FIX, env.g0 + 1, "READY")
