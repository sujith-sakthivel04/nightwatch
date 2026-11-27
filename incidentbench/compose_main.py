"""python -m incidentbench.compose_main --out incidentbench/results/run2 [--llm] [--scaled] [--cases C1,H1]

The REAL-deployment harness: runs the benchmark against the docker-compose.master.yml PostgreSQL using psycopg (PgSql, PgStore).
Reads .env (NW_ROLE_PASSWORD, POSTGRES_PASSWORD, NW_DB_HOST, NW_DB_PORT) like the replay CLI. WARNING: it WIPES the telemetry and
incident tables of that database (benchmark cases overwrite them), so use the compose database, never one you care about.
Default protocol is the full one (150 warm / 600 measure / 60 challenge, default verifier thresholds, nothing relaxed)."""
from __future__ import annotations

import argparse
import os
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch.agent import provider                                  # noqa: E402
from nightwatch.replay import engine, workload                         # noqa: E402
from nightwatch.replay.sqlio import PgSql                              # noqa: E402
from nightwatch.replay.targets import ThreadTarget                     # noqa: E402
from . import runner                                                   # noqa: E402
from .cases import ALL                                                 # noqa: E402


def dsns(env=os.environ):
    host, port, name = env.get("NW_DB_HOST", "127.0.0.1"), env.get("NW_DB_PORT", "5432"), env.get("NW_DB_NAME", "nightwatch")
    role_pw = env["NW_ROLE_PASSWORD"]
    su_pw = env["POSTGRES_PASSWORD"]
    role = lambda r: f"postgresql://{r}:{role_pw}@{host}:{port}/{name}"          # noqa: E731
    admin = f"postgresql://postgres:{su_pw}@{host}:{port}/{name}"
    return role, admin


def main(argv=None) -> int:
    provider.load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--cases", default="")
    ap.add_argument("--llm", action="store_true", help="real model for S2 and S3 (NW_LLM/NW_MODEL + key in .env)")
    ap.add_argument("--scaled", action="store_true", help="100 measured offers and relaxed p95 guardrail (quick check only)")
    a = ap.parse_args(argv)
    try:
        role_dsn, admin_dsn = dsns()
    except KeyError as e:
        sys.exit(f"missing {e.args[0]} in the environment/.env")
    proto = (workload.Protocol(seed=1101, warm=15, measure=100, challenge=40, rate=10.0, deadline_s=3.0) if a.scaled
             else workload.Protocol(seed=1101, warm=150, measure=600, challenge=60, rate=10.0, deadline_s=3.0))
    sql, su = PgSql(role_dsn), PgSql(lambda _r: admin_dsn)
    admin = lambda q: su.run("postgres", q)                                              # noqa: E731
    from shoplite.store import PgStore                                                    # noqa: E402
    mk = lambda: engine.ReplayEngine(sql, ThreadTarget(lambda: PgStore(role_dsn("nw_shop"))), proto)   # noqa: E731
    prov = provider.from_env() if a.llm else None
    want = set(a.cases.split(",")) if a.cases else None
    cases = tuple(x for x in ALL if want is None or x.id in want)
    out = Path(a.out)
    rows = runner.run_all(sql, admin, mk, out=out, cases=cases, s2_provider=prov, s3_provider=prov,
                          replay_kwargs={"f_p95_mult": Fraction(5)} if a.scaled else {})
    notes = runner.make_notes(proto.measure, prov, relaxed=a.scaled, harness="Docker harness (psycopg PgSql/PgStore against docker-compose.master.yml).")
    (out / "RESULTS.md").write_text(runner.report(rows, proto, notes))
    print(f"wrote {out / 'RESULTS.md'}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
