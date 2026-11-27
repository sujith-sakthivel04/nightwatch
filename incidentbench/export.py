"""Export the real database records of one investigation as JSON for the frontend (playback of a genuine run)."""
from __future__ import annotations

import base64
import json
from pathlib import Path

from nightwatch.replay.sqlio import lit


def q(admin, sql: str):
    """admin(sql) -> list of tuples of str. One JSON array of objects per query; base64 keeps '|' and newlines out of the way."""
    r = admin(f"SELECT replace(encode(convert_to(coalesce(json_agg(t),'[]'::json)::text,'utf8'),'base64'),E'\\n','') FROM ({sql}) t")
    return json.loads(base64.b64decode(r[0][0]))


def export_run(admin, rounds: list[dict], *, meta: dict, outcome: dict, benchmark_rows: Path | None, since: str | None = None) -> dict:
    """`since` (a timestamptz string): export only incidents created at or after it, so earlier runs in the same database
    (benchmarks, stability runs) never leak into this run's page. Without it, everything in the database is exported."""
    inc = f"(SELECT id FROM ctl.incident WHERE created >= {lit(since)}::timestamptz)" if since else "(SELECT id FROM ctl.incident)"
    data = {
        "meta": meta, "outcome": outcome, "rounds": rounds,
        "incidents": q(admin, f"SELECT id, parent, phase, created FROM ctl.incident WHERE id IN {inc} ORDER BY created"),
        "events": q(admin, f"SELECT incident, seq, step, kind, at, body FROM ctl.event WHERE incident IN {inc} ORDER BY incident, seq"),
        "hypotheses": q(admin, f"SELECT incident, id, subject, category, claim FROM ctl.hypothesis WHERE incident IN {inc} ORDER BY incident, reg_seq"),
        "predictions": q(admin, f"SELECT incident, id, hyp, rule, expected FROM ctl.prediction WHERE incident IN {inc} ORDER BY incident, reg_seq"),
        "assessments": q(admin, f"SELECT incident, pred, attempt, outcome, reason FROM ctl.assessment WHERE incident IN {inc} ORDER BY incident, pred"),
        "receipts": q(admin, f"SELECT incident, decision, reason, evidence, issued FROM ctl.receipt WHERE incident IN {inc} ORDER BY issued"),
    }
    if benchmark_rows and Path(benchmark_rows).is_file():
        bench = [json.loads(l) for l in Path(benchmark_rows).read_text().splitlines() if l.strip()]
        data["benchmark"] = [{k: r[k] for k in ("case", "split", "poison", "expected", "system", "action", "candidate", "class", "refused")} for r in bench]
    return data
