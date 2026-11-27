"""python -m nightwatch.replay.cli --broken v2 --candidate v1r   -> runs one full replay and prints the receipt as JSON.

Environment (docker-compose.master.yml defaults): NW_DB_HOST=127.0.0.1 NW_DB_PORT=5432 NW_DB_NAME=nightwatch NW_ROLE_PASSWORD=...
Uses the real PgSql (psycopg) and ProcessTarget (one uvicorn process per arm).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid

from . import engine, workload


def main(argv: list[str] | None = None, *, sql=None, target=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--broken", default="v2")
    ap.add_argument("--candidate", required=True, choices=["healthy", "v1r", "v1ok", "v2fix", "v2", "v3", "v4"])
    ap.add_argument("--seed", type=int, default=1101)
    ap.add_argument("--warm", type=int, default=150)
    ap.add_argument("--measure", type=int, default=600)
    ap.add_argument("--challenge", type=int, default=60)
    ap.add_argument("--rate", type=float, default=10.0)
    ap.add_argument("--payment-latency-ms", type=int, default=15)
    ap.add_argument("--calibration-runs", type=int, default=3, help="healthy calibration runs; the median p95 is the baseline")
    a = ap.parse_args(argv)
    env = os.environ
    if sql is None:
        from nightwatch.agent.provider import load_dotenv
        load_dotenv()                                  # reads .env (NW_ROLE_PASSWORD, NW_DB_PORT, ...) without overriding the shell
        from .sqlio import PgSql
        host, port, name, pw = env.get("NW_DB_HOST", "127.0.0.1"), env.get("NW_DB_PORT", "5432"), env.get("NW_DB_NAME", "nightwatch"), env["NW_ROLE_PASSWORD"]
        sql = PgSql(lambda role: f"postgresql://{role}:{pw}@{host}:{port}/{name}")
    if target is None:
        from .targets import ProcessTarget
        host, port, name, pw = env.get("NW_DB_HOST", "127.0.0.1"), env.get("NW_DB_PORT", "5432"), env.get("NW_DB_NAME", "nightwatch"), env["NW_ROLE_PASSWORD"]
        target = ProcessTarget(f"postgresql://nw_shop:{pw}@{host}:{port}/{name}", a.payment_latency_ms)
    eng = engine.ReplayEngine(sql, target, workload.Protocol(seed=a.seed, warm=a.warm, measure=a.measure, challenge=a.challenge, rate=a.rate), calibration_runs=a.calibration_runs)
    scope, worker, producer = (str(uuid.uuid4()) for _ in range(3))
    inc, epoch = engine.open_to_replay_pending(sql, scope, worker, producer)
    out = eng.replay(inc, epoch, producer, broken=a.broken, candidate=a.candidate)
    out["incident"] = inc
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
