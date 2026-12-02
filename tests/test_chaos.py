"""Crash-resume chaos test, on a real PostgreSQL.

The worker is killed (a BaseException, so no `except Exception` can swallow it) at the Nth database call of an investigation. A second
worker then takes over through the lease and finishes. For every crash point the finished incident must be indistinguishable from an
uninterrupted run: the same ordered events, the same dispatch slots (no duplicate probe or model slot), the same hypotheses, predictions,
observations and assessments, the same outcome. By default ~16 crash points spread over the whole run; NW_CHAOS_ALL=1 tries every call."""
import os
import sys
import uuid
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch.agent.loop import Agent                       # noqa: E402
from nightwatch.agent.provider import FakeProvider            # noqa: E402
from tests.support import live                                # noqa: E402
from tests.support.pgcluster import AVAILABLE, Cluster, PsqlSql, SqlError  # noqa: E402

pytestmark = pytest.mark.skipif(not AVAILABLE, reason="PostgreSQL server binaries not installed")


class Crash(BaseException):
    """The process died. BaseException so the agent's own `except Exception` handlers cannot absorb it."""


class Flaky:
    """Wraps a Sql and dies on the Nth call (None = never). Counts every call so the baseline run tells us how many crash points exist."""

    def __init__(self, inner, die_at=None):
        self.inner, self.die_at, self.n = inner, die_at, 0

    def run(self, role, q):
        self.n += 1
        if self.die_at is not None and self.n == self.die_at:
            raise Crash(f"killed at call {self.n}")
        return self.inner.run(role, q)


@pytest.fixture(scope="module")
def env():
    c = Cluster(port=54341).start()
    yield c, PsqlSql(c)
    c.stop()


def agent(sql, scope, producer, worker=None):
    return Agent(sql, FakeProvider(), None, live.LIVE_RUN, scope=scope, producer=producer, worker=worker or str(uuid.uuid4()),
                 bucket_s=1, baseline_s=60, window_s=60, replay_kwargs={"f_p95_mult": Fraction(5)})


def fingerprint(c, scope):
    inc = c.sql(f"SELECT id FROM ctl.incident WHERE scope='{scope}' ORDER BY created DESC LIMIT 1")[0][0]
    q = lambda s: c.sql(s.replace("$I", f"'{inc}'"))                                        # noqa: E731
    return {
        # assessment step names embed a prediction id derived from the incident id, so compare them without that suffix
        "events": [r[0].split("assess-")[0] + ("assess" if "assess-" in r[0] else "") for r in q("SELECT kind||':'||step FROM ctl.event WHERE incident=$I ORDER BY seq")],
        "dispatch": q("SELECT kind,slot::text,status FROM ctl.dispatch WHERE incident=$I ORDER BY kind,slot"),
        "counts": [q(f"SELECT count(*) FROM ctl.{t} WHERE incident=$I")[0][0] for t in ("hypothesis", "prediction", "observation", "assessment")],
        "phase": q("SELECT phase FROM ctl.incident WHERE id=$I")[0][0],
        "inc": inc,
    }


def run_with_crash(env, die_at):
    """Returns (fingerprint, total_calls_of_the_first_worker, crashed?)"""
    c, sql = env
    live.reset(c)
    live.seed(c, "v2")
    scope, producer = str(uuid.uuid4()), str(uuid.uuid4())
    a = agent(Flaky(sql, die_at), scope, producer)
    crashed = False
    try:
        out = a.investigate(live.NOW)
    except Crash:
        crashed = True
    calls = a.sql.n
    if crashed:
        row = c.sql(f"SELECT id FROM ctl.incident WHERE scope='{scope}'")
        c.sql(f"UPDATE ctl.incident SET lease_until=now()-interval '1 second' WHERE scope='{scope}' AND owner IS NOT NULL")      # the dead worker's lease runs out
        b = agent(sql, scope, producer)                                                                    # same producer identity, new worker
        out = b.resume(row[0][0], live.NOW) if row else b.investigate(live.NOW)                            # died before the incident existed
    assert out["decision"] == "REPLAY_PENDING" and out["candidate"] == "v1r", out
    return fingerprint(c, scope), calls, crashed


@pytest.fixture(scope="module")
def baseline(env):
    fp, calls, crashed = run_with_crash(env, None)
    assert not crashed and fp["phase"] == "REPLAY_PENDING"
    assert fp["counts"][0] == "4" and len(fp["dispatch"]) == 10                              # 4 hypotheses; 8 probe + 2 model slots
    return fp, calls


def points(n):
    if os.environ.get("NW_CHAOS_ALL"):
        return list(range(1, n + 1))
    k = 16
    return sorted({max(1, round(i * n / k)) for i in range(1, k + 1)} | {1, 2, n})


def test_killed_at_many_points_the_second_worker_finishes_an_identical_incident(env, baseline):
    base, n = baseline
    done = 0
    for p in points(n):
        fp, _, crashed = run_with_crash(env, p)
        assert crashed, f"point {p} of {n} did not crash"
        for k in ("events", "dispatch", "counts", "phase"):
            assert fp[k] == base[k], f"crash at call {p}/{n}: {k} differs\n got  {fp[k]}\n want {base[k]}"
        done += 1
    assert done >= 15


def test_a_live_lease_cannot_be_taken_and_an_expired_one_fences_the_old_worker(env):
    c, sql = env
    live.reset(c)
    live.seed(c, "v2")
    scope, producer = str(uuid.uuid4()), str(uuid.uuid4())
    # find a crash point where the dead worker still owns the incident (the call count is stable for this seed)
    n_total = run_with_crash(env, None)[1]
    for p in range(6, n_total):
        live.reset(c); live.seed(c, "v2")
        scope = str(uuid.uuid4())
        a = agent(Flaky(sql, p), scope, producer)
        try:
            a.investigate(live.NOW)
        except Crash:
            pass
        row = c.sql(f"SELECT id,epoch,owner FROM ctl.incident WHERE scope='{scope}'")
        if row and row[0][2]:
            break
    inc, e1, _ = row[0]
    b = agent(sql, scope, producer)
    with pytest.raises(SqlError, match="lease held by another worker"):
        b.resume(inc, live.NOW)                                                                # dead worker's lease has not expired yet
    c.sql(f"UPDATE ctl.incident SET lease_until=now()-interval '1 second' WHERE id='{inc}'")
    out = b.resume(inc, live.NOW)
    e2 = int(c.sql(f"SELECT epoch FROM ctl.incident WHERE id='{inc}'")[0][0])
    assert out["decision"] == "REPLAY_PENDING" and e2 > int(e1)
    # the zombie wakes up and tries to write with its old epoch: fenced out
    with pytest.raises(SqlError, match="terminal|stale or expired lease"):
        sql.run("nw_agent", f"SELECT ctl.append_event('{inc}',{e1},'{producer}','zombie','NOTE','{{}}'::jsonb)")


def test_a_finished_incident_cannot_be_resumed_or_duplicated(env):
    c, sql = env
    live.reset(c)
    live.seed(c, "slow")                                                                       # escalates: terminal phase
    scope, producer = str(uuid.uuid4()), str(uuid.uuid4())
    out = agent(sql, scope, producer).investigate(live.NOW)
    assert out["decision"] == "ESCALATED"
    before = fingerprint(c, scope)
    with pytest.raises(SqlError, match="terminal"):
        agent(sql, scope, producer).resume(before["inc"], live.NOW)
    assert fingerprint(c, scope) == before
