"""python -m incidentbench.stability_main --broken v4 --candidate v1ok --repeat 10 --out incidentbench/results/stability_v1ok.json
Compose-database harness (psycopg), same setup as compose_main. WIPES incident state of that database. Full protocol by default."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch.agent import provider                                  # noqa: E402
from nightwatch.replay import engine, workload                         # noqa: E402
from nightwatch.replay.sqlio import PgSql                              # noqa: E402
from nightwatch.replay.targets import ThreadTarget                     # noqa: E402
from . import compose_main, stability                                  # noqa: E402


def main(argv=None) -> int:
    provider.load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--broken", default="v2"); ap.add_argument("--candidate", required=True)
    ap.add_argument("--repeat", type=int, default=10); ap.add_argument("--out", required=True)
    ap.add_argument("--scaled", action="store_true")
    a = ap.parse_args(argv)
    role_dsn, admin_dsn = compose_main.dsns()
    proto = (workload.Protocol(seed=1101, warm=15, measure=100, challenge=40, rate=10.0, deadline_s=3.0) if a.scaled
             else workload.Protocol(seed=1101, warm=150, measure=600, challenge=60, rate=10.0, deadline_s=3.0))
    sql, su = PgSql(role_dsn), PgSql(lambda _r: admin_dsn)
    admin = lambda q: su.run("postgres", q)                                              # noqa: E731
    from shoplite.store import PgStore                                                    # noqa: E402
    mk = lambda: engine.ReplayEngine(sql, ThreadTarget(lambda: PgStore(role_dsn("nw_shop"))), proto)   # noqa: E731
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".jsonl")
    def on_row(r):                                                       # partial results survive an interruption
        with partial.open("a") as f:
            f.write(json.dumps(r) + "\n")
        print("run", r["run"], r["decision"], r["reason"], "F/healthy p95 =", r["f_over_healthy"], file=sys.stderr)
    res = stability.run_stability(sql, admin, mk, broken=a.broken, candidate=a.candidate, n=a.repeat, on_row=on_row)
    out.write_text(json.dumps(res, indent=2))
    print(json.dumps({k: res[k] for k in ("broken", "candidate", "runs", "tally")}), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
