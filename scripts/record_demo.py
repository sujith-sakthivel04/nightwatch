"""python scripts/record_demo.py --case C1 --out frontend/data/run_c1.json

Runs ONE IncidentBench case through NightWatch (S3) on the sandbox harness and exports the real database records
(events, hypotheses, predictions, assessments, receipts) so the frontend can play back a genuine run.
Telemetry is synthetic and the proposals come from the scripted FakeProvider; everything after that is real code."""
from __future__ import annotations
import argparse, json, sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "services" / "shoplite"))
from nightwatch.replay import engine, workload                      # noqa: E402
from nightwatch.replay.targets import ThreadTarget                  # noqa: E402
from tests.support.pgcluster import Cluster, PsqlSql, PsqlStore     # noqa: E402
from incidentbench import runner                                    # noqa: E402
from incidentbench.cases import ALL                                 # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="C1"); ap.add_argument("--out", required=True)
    ap.add_argument("--measure", type=int, default=100); ap.add_argument("--warm", type=int, default=15); ap.add_argument("--challenge", type=int, default=40)
    a = ap.parse_args()
    proto = workload.Protocol(seed=1101, warm=a.warm, measure=a.measure, challenge=a.challenge, rate=10.0, deadline_s=3.0)
    c = Cluster(port=54341).start()
    try:
        sql = PsqlSql(c)
        mk = lambda: engine.ReplayEngine(sql, ThreadTarget(lambda: PsqlStore(c)), proto, calibration_runs=1)   # noqa: E731
        case = next(x for x in ALL if x.id == a.case)
        # run only S3 for the recording: reuse run_all then read what it left in the database (S3 runs last)
        rows = runner.run_all(sql, lambda s: c.sql(s), mk, out=Path("/tmp/rec_out"), cases=(case,), replay_kwargs={"f_p95_mult": Fraction(5)})
        s3 = next(r for r in rows if r["system"] == "S3")
        from incidentbench import export
        admin = lambda s: c.sql(s)                                                      # noqa: E731
        data = export.export_run(admin, s3["raw"]["rounds"],
                                 meta={"case": case.id, "honesty": ["Telemetry is SYNTHETIC (SQL-generated).", "Hypotheses are scripted by FakeProvider; validation, probes, assessment, ranking and replay are real code.",
                                                                    "Replay protocol scaled down: %d measured offers, F p95 guardrail 5x healthy." % a.measure],
                                       "protocol": {"warm": a.warm, "measure": a.measure, "challenge": a.challenge, "rate": 10.0}},
                                 outcome={k: s3[k] for k in ("action", "candidate", "class", "refused", "replays", "model_calls", "probe_calls", "seconds")},
                                 benchmark_rows=ROOT / "incidentbench/results/run1/rows.jsonl")
        Path(a.out).write_text(json.dumps(data, indent=1, default=str))
        print("wrote", a.out, {k: len(v) for k, v in data.items() if isinstance(v, list)}, file=sys.stderr)
    finally:
        c.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
