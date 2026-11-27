"""How stable is the verifier? Replay the SAME candidate N times against the SAME broken release and tally the decisions.

A known-good fix that is sometimes refused is a false refusal (safe side but it costs an incident); a known-bad one that is
sometimes verified would be a false verification (unsafe). Both rates are reported with every run's evidence, nothing hidden."""
from __future__ import annotations

import uuid
from collections import Counter
from typing import Callable

from nightwatch.replay import engine as eng_mod, ids
from nightwatch.replay.sqlio import lit

from . import telemetry


def run_stability(sql, admin, make_engine: Callable[[], object], *, broken: str, candidate: str, n: int,
                  on_row: Callable[[dict], None] | None = None) -> dict:
    rows = []
    for i in range(n):
        telemetry.reset_incidents(admin)                                         # a previous run's incident would block opening the next
        admin(f"UPDATE ctl.target SET image={lit(ids.release_image(broken))} WHERE service='shop'")
        admin(f"UPDATE ctl.release SET eligible = (image = {lit(ids.release_image(candidate))}) WHERE service='shop'")
        eng = make_engine()
        scope, worker, producer = (str(uuid.uuid4()) for _ in range(3))
        inc, epoch = eng_mod.open_to_replay_pending(sql, scope, worker, producer)
        out = eng.replay(inc, epoch, producer, broken=broken, candidate=candidate)
        ev = out["evidence"]
        f, h = ev["arms"]["F"], ev["healthy"]
        row = {"run": i + 1, "decision": out["decision"], "reason": out["reason"], "failed_rules": ev.get("failed_rules"),
               "f_failed": f["failed"], "f_p95_us": f["p95_us"], "healthy_p95_us": h["p95_us"], "healthy_p95_us_runs": h.get("p95_us_runs"),
               "f_over_healthy": round(f["p95_us"] / h["p95_us"], 2) if h["p95_us"] else None}
        rows.append(row)
        if on_row:
            on_row(row)
    tally = Counter(f"{r['decision']}:{r['reason']}" for r in rows)
    return {"broken": broken, "candidate": candidate, "runs": n, "tally": dict(tally), "rows": rows}
