"""python -m incidentbench --out incidentbench/results/<name> [--cases C1,H1] [--scaled]

Sandbox/dev harness: throwaway local PostgreSQL + psql-backed stores (needs a PostgreSQL server install, Linux/WSL).
For the Docker stack use incidentbench.compose_main (psycopg)."""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch.replay import engine, workload                        # noqa: E402
from nightwatch.replay.targets import ThreadTarget                    # noqa: E402
from tests.support.pgcluster import Cluster, PsqlSql, PsqlStore       # noqa: E402
from nightwatch.agent import provider                                 # noqa: E402
from . import runner                                                  # noqa: E402
from .cases import select                                                # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cases", default="")
    ap.add_argument("--measure", type=int, default=100)
    ap.add_argument("--warm", type=int, default=15)
    ap.add_argument("--challenge", type=int, default=40)
    ap.add_argument("--llm", action="store_true", help="use the real model named by NW_LLM/NW_MODEL (+ API key) for S2 and S3")
    ap.add_argument("--grammar", choices=["threshold", "contrast"], default="threshold", help="scripted S3 (FakeProvider) prediction grammar; threshold = the frozen headline runs")
    a = ap.parse_args()
    proto = workload.Protocol(seed=1101, warm=a.warm, measure=a.measure, challenge=a.challenge, rate=10.0, deadline_s=3.0)
    c = Cluster(port=54340).start()
    try:
        sql = PsqlSql(c)
        mk = lambda: engine.ReplayEngine(sql, ThreadTarget(lambda: PsqlStore(c)), proto, calibration_runs=1)  # noqa: E731
        want = set(a.cases.split(",")) if a.cases else None
        cases = select(want)
        out = Path(a.out)
        prov = provider.from_env() if a.llm else (provider.FakeProvider(a.grammar) if a.grammar != 'threshold' else None)
        rows = runner.run_all(sql, lambda q: c.sql(q), mk, out=out, cases=cases, s2_provider=prov, s3_provider=prov, replay_kwargs={"f_p95_mult": Fraction(5)})
        notes = runner.make_notes(a.measure, prov, relaxed=True, harness="Sandbox harness (psql-backed stores).")
        (out / "RESULTS.md").write_text(runner.report(rows, proto, notes))
    finally:
        c.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
