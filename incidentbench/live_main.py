"""python -m incidentbench.live_main --out frontend/data/run_live.json [--llm] [--scaled]

LIVE end-to-end on the docker-compose.master.yml PostgreSQL (psycopg): the real shop service serves traffic (healthy release, then a
bad deploy) and writes the spans; NightWatch detects the incident from those spans, investigates, proposes the rollback, the replay
verifier REFUSES it, and a follow-up fix is VERIFIED. Exports the real records for the frontend.
WIPES telemetry/incident tables of the target database (compose DB only). UNVERIFIED on a real driver until Claude Code runs it."""
from __future__ import annotations

import argparse
import json
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch.agent import provider                                  # noqa: E402
from nightwatch.agent.loop import Agent                                # noqa: E402
from nightwatch.replay import engine, workload                         # noqa: E402
from nightwatch.replay.sqlio import PgSql                              # noqa: E402
from nightwatch.replay.targets import ThreadTarget                     # noqa: E402
from . import compose_main, export, live_production, telemetry         # noqa: E402


def main(argv=None) -> int:
    provider.load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--llm", action="store_true")
    ap.add_argument("--scaled", action="store_true", help="100 measured offers and relaxed p95 guardrail (quick check only)")
    ap.add_argument("--bench", default="incidentbench/results/run1/rows.jsonl", help="benchmark rows to embed for the page")
    a = ap.parse_args(argv)
    try:
        role_dsn, admin_dsn = compose_main.dsns()
    except KeyError as e:
        sys.exit(f"missing {e.args[0]} in the environment/.env")
    proto = (workload.Protocol(seed=1101, warm=15, measure=100, challenge=40, rate=10.0, deadline_s=3.0) if a.scaled
             else workload.Protocol(seed=1101, warm=150, measure=600, challenge=60, rate=10.0, deadline_s=3.0))
    sql, su = PgSql(role_dsn), PgSql(lambda _r: admin_dsn)
    admin = lambda q: su.run("postgres", q)                                              # noqa: E731
    from shoplite.store import PgStore                                                    # noqa: E402
    made = live_production.produce(sql, admin, lambda env: ThreadTarget(lambda: PgStore(role_dsn("nw_shop")), extra_env=env), healthy_s=60, bad_s=30)
    print("live traffic:", json.dumps({k: v for k, v in made.items() if k in ("healthy", "bad", "spans")}), file=sys.stderr)
    since = admin("SELECT now()")[0][0]                                   # only incidents from here on belong to this run
    prov = provider.from_env() if a.llm else provider.FakeProvider()
    eng = engine.ReplayEngine(sql, ThreadTarget(lambda: PgStore(role_dsn("nw_shop"))), proto)
    agent = Agent(sql, prov, eng, telemetry.LIVE_RUN, bucket_s=1, baseline_s=50, window_s=40,
                  replay_kwargs={"f_p95_mult": Fraction(5)} if a.scaled else {})
    rounds = agent.investigate_until_resolved(made["now"])
    print("rounds:", [(r.get("candidate"), r["decision"], r.get("reason")) for r in rounds], file=sys.stderr)
    honesty = ["The shop service, its spans, the failures, the latencies and the deploy order in this run are REAL (produced by the running code).",
               "The traffic is a seeded synthetic workload and the payment dependency is an in-process stub. The defect (release v2) is planted.",
               ("Hypotheses came from a real model (%s); everything after proposals is validated by deterministic code." % getattr(prov, "model", type(prov).__name__)) if a.llm
               else "Hypotheses are scripted by FakeProvider; validation, probes, assessment, ranking and replay are real code.",
               ("Replay protocol scaled down: %d measured offers, F p95 guardrail 5x healthy." % proto.measure) if a.scaled
               else "Replay protocol: %d measured offers, default verifier thresholds." % proto.measure]
    data = export.export_run(admin, rounds, meta={"case": "LIVE", "honesty": honesty, "protocol": {"warm": proto.warm, "measure": proto.measure, "challenge": proto.challenge, "rate": proto.rate}},
                             outcome={"rounds": len(rounds), "decisions": [r["decision"] for r in rounds]}, benchmark_rows=ROOT / a.bench, since=since)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(data, indent=1, default=str))
    print("wrote", a.out, file=sys.stderr)
    return 0 if [r["decision"] for r in rounds][-1:] == ["VERIFIED_REPLAY"] else 2


if __name__ == "__main__":
    sys.exit(main())
