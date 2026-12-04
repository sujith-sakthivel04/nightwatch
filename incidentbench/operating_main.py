"""python -m incidentbench.operating_main --seeds 10 --out incidentbench/results/operating.json [--backend compose|cluster]

Operating characteristics of the verifier: what does it do with fixes that are NOT cleanly good?
Each variant fixes the dropped-codes defect of v2 but is not perfect: a leftover failure rate (0.5% .. 10%) or extra latency (+60 ms,
+250 ms). v2fix is the clean control. Every variant is replayed on the same list of workload seeds (a paired design), so a difference
between two variants comes from the release, not from the workload. A different seed per replay gives real sampling variation, which a
repeat of one seeded workload (the false-accept experiment) does not. Decisions are tallied; nothing is relabelled afterwards.

Backends: `compose` = the docker-compose Postgres (same as stability_main); `cluster` = a throwaway local Postgres from tests/support
(used for the committed results; the environment is recorded in the output). Thresholds are the verifier defaults, f_p95_mult=2."""
from __future__ import annotations

import argparse
import json
import platform
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch.replay import engine as eng_mod, ids, workload         # noqa: E402
from nightwatch.replay.sqlio import lit                                # noqa: E402
from nightwatch.replay.targets import ThreadTarget                     # noqa: E402

# (name, what it is). The honest question per row is what the verifier does, not whether it "should" accept: the thresholds are its design.
VARIANTS = [("v2fix", "clean fix (control)"), ("v5p5", "fix + 0.5% random failures"), ("v5p10", "fix + 1% random failures (= the ceiling)"),
            ("v5p30", "fix + 3% random failures"), ("v5p60", "fix + 6% random failures"), ("v5p100", "fix + 10% random failures"),
            ("v5s60", "correct fix, +60 ms per checkout"), ("v5s250", "correct fix, +250 ms per checkout")]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (max(0.0, c - h), min(1.0, c + h))


def summarize(rows: list[dict]) -> list[dict]:
    out = []
    for name, desc in VARIANTS:
        rs = [r for r in rows if r["variant"] == name]
        if not rs:
            continue
        n = len(rs)
        c = Counter(r["decision"] for r in rs)
        lo, hi = wilson(c["VERIFIED_REPLAY"], n)
        out.append({"variant": name, "what": desc, "n": n, "accepted": c["VERIFIED_REPLAY"], "refused": c["REFUSED"], "inconclusive": c["INCONCLUSIVE"],
                    "accept_ci95": [round(lo, 3), round(hi, 3)],
                    "mean_f_failed": round(sum(r["f_failed"] for r in rs) / n, 2),
                    "mean_f_over_healthy_p95": round(sum(r["f_p95_us"] / r["healthy_p95_us"] for r in rs) / n, 2),
                    "reasons": dict(Counter(f"{r['reason']}:{','.join(r['failed_rules'] or [])}" for r in rs if r["decision"] != "VERIFIED_REPLAY"))})
    return out


def table(summary: list[dict], measure: int) -> str:
    L = [f"| Variant | What it is | N | Accepted | Refused | Inconclusive | Accept rate (95% CI) | Mean failures in F (of {measure}) | Mean F p95 / healthy p95 |",
         "|---|---|---|---|---|---|---|---|---|"]
    for s in summary:
        L.append(f"| {s['variant']} | {s['what']} | {s['n']} | {s['accepted']} | {s['refused']} | {s['inconclusive']} | "
                 f"{s['accepted'] / s['n']:.0%} ({s['accept_ci95'][0]:.0%}-{s['accept_ci95'][1]:.0%}) | {s['mean_f_failed']} | {s['mean_f_over_healthy_p95']} |")
    return "\n".join(L)


def backend(name: str):
    """returns (sql, admin, make_store_factory, cleanup, environment)"""
    if name == "cluster":
        from tests.support.pgcluster import Cluster, PsqlSql, PsqlStore
        c = Cluster(port=54399).start()
        sql = PsqlSql(c)
        return sql, (lambda q: c.sql(q)), (lambda: PsqlStore(c)), c.stop, {"backend": "local postgres 16 (throwaway cluster)", "host": platform.platform(), "cpus": __import__("os").cpu_count()}
    from nightwatch.agent import provider
    from nightwatch.replay.sqlio import PgSql
    from shoplite.store import PgStore
    from . import compose_main
    provider.load_dotenv()
    role_dsn, admin_dsn = compose_main.dsns()
    su = PgSql(lambda _r: admin_dsn)
    return PgSql(role_dsn), (lambda q: su.run("postgres", q)), (lambda: PgStore(role_dsn("nw_shop"))), (lambda: None), \
        {"backend": "docker compose postgres", "host": platform.platform(), "cpus": __import__("os").cpu_count()}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--base-seed", type=int, default=2000)
    ap.add_argument("--variants", default="", help="comma list, e.g. v2fix,v5p30")
    ap.add_argument("--backend", choices=["compose", "cluster"], default="compose")
    ap.add_argument("--recal", type=int, default=8, help="re-measure the healthy baseline (median of 3 runs) every N replays and reuse it in between; 1 = every replay")
    ap.add_argument("--rate", type=float, default=10.0, help="offered requests/s. 10 is the headline protocol; higher only shortens the run (recorded in the output)")
    ap.add_argument("--scaled", action="store_true", help="scaled-down protocol (NOT the headline protocol)")
    ap.add_argument("--out", default="incidentbench/results/operating.json")
    a = ap.parse_args(argv)
    want = set(filter(None, a.variants.split(",")))
    variants = [v for v in VARIANTS if not want or v[0] in want]
    P = dict(warm=15, measure=100, challenge=40) if a.scaled else dict(warm=150, measure=600, challenge=60)
    sql, admin, mkstore, cleanup, envinfo = backend(a.backend)
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".jsonl")
    done = [json.loads(x) for x in partial.read_text().splitlines()] if partial.exists() else []      # resumable
    have = {(r["variant"], r["seed"]) for r in done}
    rows, t0 = list(done), time.time()
    cal: dict = {"n": 0, "val": None}                              # healthy baseline, shared across replays (halves the run time); each row records the one it used

    def shared_calibrate(eng):
        orig = eng.calibrate

        def f():
            if cal["val"] is None or cal["n"] % a.recal == 0:
                cal["val"] = orig()
            cal["n"] += 1
            return cal["val"]
        eng.calibrate = f
    from . import telemetry
    try:
        for i in range(a.seeds):                                  # seed-major: an interrupted run still has every variant at the same seeds
            seed = a.base_seed + i
            for name, _desc in variants:
                if (name, seed) in have:
                    continue
                proto = workload.Protocol(seed=seed, rate=a.rate, deadline_s=3.0, **P)
                telemetry.reset_incidents(admin)
                admin(f"UPDATE ctl.target SET image={lit(ids.release_image('v2'))} WHERE service='shop'")
                admin(f"UPDATE ctl.release SET eligible = (image = {lit(ids.release_image(name))}) WHERE service='shop'")
                eng = eng_mod.ReplayEngine(sql, ThreadTarget(mkstore), proto, calibration_runs=3)
                shared_calibrate(eng)
                scope, worker, producer = (str(uuid.uuid4()) for _ in range(3))
                inc, epoch = eng_mod.open_to_replay_pending(sql, scope, worker, producer)
                res = eng.replay(inc, epoch, producer, broken="v2", candidate=name)
                ev = res["evidence"]
                row = {"variant": name, "seed": seed, "decision": res["decision"], "reason": res["reason"], "failed_rules": ev.get("failed_rules"),
                       "f_failed": ev["arms"]["F"]["failed"], "b_failed": ev["arms"]["B"]["failed"], "c_failed": ev["arms"]["C"]["failed"],
                       "f_p95_us": ev["arms"]["F"]["p95_us"], "healthy_p95_us": ev["healthy"]["p95_us"], "receipt": res.get("receipt")}
                rows.append(row)
                with partial.open("a") as f:
                    f.write(json.dumps(row) + "\n")
                print(f"seed {seed} {name}: {res['decision']} {res['reason']} F_failed={row['f_failed']} ({int(time.time() - t0)}s)", file=sys.stderr, flush=True)
    finally:
        cleanup()
    summary = summarize(rows)
    final = {"protocol": "scaled" if a.scaled else "full", "measure": P["measure"], "rate": a.rate, "seeds": a.seeds, "base_seed": a.base_seed, "replays": len(rows),
             "environment": envinfo, "summary": summary, "rows": rows, "seconds": int(time.time() - t0)}
    out.write_text(json.dumps(final, indent=2))
    md = out.with_suffix(".md")
    md.write_text(f"Operating characteristics of the verifier ({final['protocol']} protocol, {a.seeds} paired workload seeds from {a.base_seed}, "
                  f"{a.rate:g} offered req/s, healthy baseline re-measured every {a.recal} replays).\n\nEnvironment: {envinfo}.\n\n"
                  + table(summary, P["measure"]) + "\n")
    print(table(summary, P["measure"]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
