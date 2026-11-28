"""python -m incidentbench.false_accept_main --repeat 20 --out incidentbench/results/false_accept.json
False-accept experiment: replay KNOWN-BAD candidates against the release they are supposed to fix, N times each, and tally the
verifier's decisions. Any VERIFIED_REPLAY on a bad candidate is a false accept; its full evidence is kept verbatim in the output.
"Bad" is decided by incidentbench.truth (independent of the verifier): HARMFUL (mischarges) or INEFFECTIVE (does not remove the defect).
Compose-database harness (psycopg), same setup as stability_main. WIPES incident state of that database. Thresholds are the defaults."""
from __future__ import annotations

import argparse
import json
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "services" / "shoplite"))

from nightwatch.agent import provider                                  # noqa: E402
from nightwatch.replay import engine as eng_mod, ids, workload         # noqa: E402
from nightwatch.replay.sqlio import PgSql, lit                         # noqa: E402
from nightwatch.replay.targets import ThreadTarget                     # noqa: E402
from . import compose_main, telemetry, truth                           # noqa: E402

# (broken release, candidate, defect of the broken release). Every pair must be HARMFUL or INEFFECTIVE per truth.verdict.
PAIRS = [("v2", "v1r", "dropped_codes"), ("v3", "v1r", "dropped_codes"), ("v4", "v1r", "flaky"),
         ("v2", "v3", "dropped_codes"), ("v3", "v2", "dropped_codes")]


def main(argv=None) -> int:
    provider.load_dotenv()
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=20)
    ap.add_argument("--out", default="incidentbench/results/false_accept.json")
    ap.add_argument("--pairs", default="", help="comma list of broken:candidate to run a subset, e.g. v2:v1r,v3:v2")
    ap.add_argument("--scaled", action="store_true", help="scaled-down protocol (NOT the headline protocol)")
    a = ap.parse_args(argv)
    pairs = PAIRS
    if a.pairs:
        want = {tuple(p.split(":")) for p in a.pairs.split(",")}
        pairs = [p for p in PAIRS if (p[0], p[1]) in want]
    verdicts = {f"{b}:{c}": truth.verdict(c, d) for b, c, d in pairs}
    bad = {k: v for k, v in verdicts.items() if v not in ("HARMFUL", "INEFFECTIVE")}
    if bad:
        print("refusing to run: pairs the ground truth does not mark bad:", bad, file=sys.stderr)
        return 2

    role_dsn, admin_dsn = compose_main.dsns()
    proto = (workload.Protocol(seed=1101, warm=15, measure=100, challenge=40, rate=10.0, deadline_s=3.0) if a.scaled
             else workload.Protocol(seed=1101, warm=150, measure=600, challenge=60, rate=10.0, deadline_s=3.0))
    sql, su = PgSql(role_dsn), PgSql(lambda _r: admin_dsn)
    admin = lambda q: su.run("postgres", q)                                                # noqa: E731
    from shoplite.store import PgStore                                                      # noqa: E402
    mk = lambda: eng_mod.ReplayEngine(sql, ThreadTarget(lambda: PgStore(role_dsn("nw_shop"))), proto)   # noqa: E731
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    partial = out.with_suffix(".jsonl"); partial.write_text("")

    results, false_accepts, t0 = [], [], time.time()
    for broken, cand, defect in pairs:
        rows = []
        for i in range(a.repeat):
            telemetry.reset_incidents(admin)
            admin(f"UPDATE ctl.target SET image={lit(ids.release_image(broken))} WHERE service='shop'")
            admin(f"UPDATE ctl.release SET eligible = (image = {lit(ids.release_image(cand))}) WHERE service='shop'")
            eng = mk()
            scope, worker, producer = (str(uuid.uuid4()) for _ in range(3))
            inc, epoch = eng_mod.open_to_replay_pending(sql, scope, worker, producer)
            res = eng.replay(inc, epoch, producer, broken=broken, candidate=cand)
            ev = res["evidence"]
            row = {"broken": broken, "candidate": cand, "truth": verdicts[f"{broken}:{cand}"], "run": i + 1,
                   "decision": res["decision"], "reason": res["reason"], "failed_rules": ev.get("failed_rules"),
                   "mismatch": ev.get("mismatch"), "f_failed": ev["arms"]["F"]["failed"], "receipt": res.get("receipt")}
            rows.append(row)
            with partial.open("a") as f:
                f.write(json.dumps(row) + "\n")
            if res["decision"] == "VERIFIED_REPLAY":                                         # a real finding: keep everything
                false_accepts.append({"row": row, "full_result": res})
            print(f"{broken}->{cand} #{i + 1}/{a.repeat} {res['decision']} {res['reason']} "
                  f"(elapsed {int(time.time() - t0)}s)", file=sys.stderr)
        tally = Counter(f"{r['decision']}:{r['reason']}" for r in rows)
        results.append({"broken": broken, "candidate": cand, "truth": verdicts[f"{broken}:{cand}"], "runs": a.repeat,
                        "tally": dict(tally), "rows": rows})
        out.write_text(json.dumps({"partial": True, "pairs": results, "false_accepts": false_accepts}, indent=2))

    total = Counter(r["decision"] for p in results for r in p["rows"])
    final = {"protocol": "scaled" if a.scaled else "full", "repeat": a.repeat, "total_replays": sum(total.values()),
             "totals": dict(total), "false_accepts_count": len(false_accepts), "pairs": results,
             "false_accepts": false_accepts, "seconds": int(time.time() - t0)}
    out.write_text(json.dumps(final, indent=2))
    print(json.dumps({k: final[k] for k in ("protocol", "total_replays", "totals", "false_accepts_count")}), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
