"""Real telemetry: the running shop writes the spans the agent investigates. Slow (~3 min)."""
import sys
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from incidentbench import live_production, telemetry                  # noqa: E402
from nightwatch.agent.loop import Agent                               # noqa: E402
from nightwatch.agent.provider import FakeProvider                    # noqa: E402
from nightwatch.replay import engine, workload                        # noqa: E402
from nightwatch.replay.targets import ThreadTarget                    # noqa: E402
from tests.support.pgcluster import AVAILABLE, Cluster, PsqlSql, PsqlStore  # noqa: E402

pytestmark = pytest.mark.skipif(not AVAILABLE, reason="PostgreSQL server binaries not installed")
PROTO = workload.Protocol(seed=7, warm=8, measure=40, challenge=15, rate=10.0, deadline_s=3.0)


def test_agent_investigates_spans_written_by_the_real_shop():
    c = Cluster(port=54335).start()
    try:
        sql = PsqlSql(c)
        made = live_production.produce(sql, lambda q: c.sql(q), lambda env: ThreadTarget(lambda: PsqlStore(c), extra_env=env),
                                       healthy_s=60, bad_s=30)
        assert made["spans"] >= 0.9 * (made["healthy"]["sent"] + made["bad"]["sent"])        # the shop really wrote them
        assert made["healthy"]["failed"] == 0 and made["bad"]["failed"] > 0                    # v2 really fails requests
        eng = engine.ReplayEngine(sql, ThreadTarget(lambda: PsqlStore(c)), PROTO, calibration_runs=1)
        agent = Agent(sql, FakeProvider(), eng, telemetry.LIVE_RUN, bucket_s=1, baseline_s=50, window_s=40,
                      replay_kwargs={"f_p95_mult": Fraction(5)})
        rounds = agent.investigate_until_resolved(made["now"])
        print("ROUNDS", [(r.get("candidate"), r["decision"], r.get("reason")) for r in rounds])
        assert [r["decision"] for r in rounds] == ["REFUSED", "VERIFIED_REPLAY"], rounds
        assert rounds[0]["candidate"] == "v1r" and rounds[0]["reason"] == "BUSINESS_MISMATCH"
        assert rounds[1]["candidate"] == "v2fix"
    finally:
        c.stop()
