"""Postmortem generator: a markdown report built from the incident's own records.

Deterministic. No model is called and nothing is written to the database; the report is read through the read-only role (nw_reader), so the
same incident always yields the same text. Every number and sentence below comes from a row; where a fact is missing the report says so
instead of filling it in. It also re-computes the event hash chain inside the database, so a report states whether the log it was
built from is intact."""
from __future__ import annotations

import json

from .agent.loop import IMAGE_NAME
from .replay.sqlio import Sql, lit

# Mirrors reasoning.rank: eliminated = any CONTRADICTS; survivor = not eliminated and any SUPPORTS.
_CHAIN_SQL = """
SELECT count(*) AS n,
       count(*) FILTER (WHERE ok) AS good,
       min(seq) FILTER (WHERE NOT ok) AS first_bad
  FROM (SELECT seq, hash = encode(sha256(convert_to(
               coalesce(lag(hash) OVER (ORDER BY seq), repeat('0',64))||'|'||incident||'|'||seq||'|'||kind||'|'||step||'|'||body::text,'UTF8')),'hex') AS ok
          FROM ctl.event WHERE incident={inc}::uuid) t"""


def _js(v):
    return v if isinstance(v, (dict, list)) or v is None else json.loads(v)


def _label(k, n: int = 40) -> str:
    """Telemetry-supplied group labels are untrusted: keep printable ASCII, drop backticks/markup, cap the length."""
    t = "".join(c if 32 <= ord(c) < 127 and c not in "`<>|" else "?" for c in str(k))
    return t if len(t) <= n else t[: n - 1] + "…"


def _rel(image: str | None) -> str:
    return IMAGE_NAME.get(image, (image or "?")[:12])


def _cell(s) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def build(sql: Sql, incident: str) -> str:
    R = lambda q: sql.run("nw_reader", q.replace("$I", f"{lit(incident)}::uuid"))      # noqa: E731
    inc = R("SELECT phase,created,parent,epoch,seq FROM ctl.incident WHERE id=$I")
    if not inc:
        raise KeyError(f"no such incident {incident}")
    phase, created, parent, epoch, nevents = inc[0]
    events = R("SELECT seq,at,kind,step,body::text FROM ctl.event WHERE incident=$I ORDER BY seq")
    L: list[str] = []
    w = L.append

    # ---- headline
    receipt = R("SELECT id,digest,decision,reason,evidence::text,issued,expires FROM ctl.receipt WHERE incident=$I")
    action = R("SELECT a.id,a.status,a.started,a.finished,a.observed::text,a.approved_by FROM ctl.action a WHERE a.incident=$I")
    w(f"# Incident postmortem `{incident[:8]}`")
    w("")
    outcome = {"VERIFIED_REPLAY": "a candidate fix was verified by replay",
               "REFUSED": "the candidate fix was refused by the verifier",
               "INCONCLUSIVE": "the replay was inconclusive",
               "ESCALATED": "NightWatch escalated to a human without proposing a fix",
               "REPLAY_PENDING": "a candidate was chosen but no replay verdict exists yet"}.get(phase, f"the incident is in phase {phase}")
    w(f"**Outcome:** {phase}: {outcome}.  ")
    w(f"**Opened:** {created}  |  **Lease epochs used:** {epoch} (more than 1 means a worker was replaced)  |  **Events:** {nevents}  ")
    if parent:
        w(f"**Follow-up to:** `{parent}` (an earlier candidate was refused or inconclusive)  ")
    w("")

    # ---- integrity
    n, good, bad = R(_CHAIN_SQL.format(inc="$I"))[0]
    if int(n) == int(good):
        w(f"**Log integrity:** all {n} events re-hash correctly; the hash chain is intact.")
    else:
        w(f"**Log integrity: BROKEN.** {int(n) - int(good)} of {n} events fail re-hashing, first at event {bad}. Do not rely on this report.")
    w("")

    # ---- what was detected
    det = next((_js(b) for _, _, k, _, b in events if k == "DETECTED"), None)
    loc = next((_js(b) for _, _, k, _, b in events if k == "LOCALIZED"), None)
    w("## What happened")
    if det:
        w(f"- Error-rate change detected: onset {det['onset']}, alarm {det['alarm']} (baseline mean {det['mu']:.4f}, sd {det['sigma']:.4f}).")
    else:
        w("- No DETECTED event recorded.")
    if loc:
        groups = ", ".join(f"`{_label(k)}`: {v['err']}/{v['n']} errors" for k, v in sorted((loc.get('split_by_code') or {}).items()))
        w(f"- Localized to {loc.get('service')} {loc.get('route')}. Errors by promo code (labels are telemetry text, shown quoted and shortened, never interpreted): {groups or 'n/a'}.")
    w("")

    # ---- hypotheses
    hyps = R("SELECT h.id,h.category,h.claim FROM ctl.hypothesis h WHERE h.incident=$I ORDER BY h.reg_seq")
    w("## Hypotheses considered")
    if not hyps:
        w("None were registered.")
    else:
        w("Predictions were registered before any evidence was observed; each row is judged by fixed rules, not by the model.")
        w("")
        w("| Hypothesis | Verdict | Prediction | Result | Why |")
        w("|---|---|---|---|---|")
        for hid, cat, claim in hyps:
            rows = R(f"SELECT p.rule,coalesce(a.outcome::text,'not assessed'),coalesce(a.reason,''),coalesce(o.lineage,''),p.expected->>'necessary' "
                     f"FROM ctl.prediction p LEFT JOIN ctl.assessment a ON a.incident=p.incident AND a.pred=p.id "
                     f"LEFT JOIN ctl.observation o ON o.incident=p.incident AND o.key=p.key "
                     f"WHERE p.incident=$I AND p.hyp={lit(hid)}::uuid ORDER BY p.reg_seq")
            outs = [r[1] for r in rows]
            if "CONTRADICTS" in outs:
                verdict = "eliminated"
            elif "SUPPORTS" in outs:
                verdict = "survives"
            else:
                verdict = "no support"
            for i, (rule, res, why, _lin, _nec) in enumerate(rows):
                w(f"| {_cell(cat + ': ' + claim) if i == 0 else ''} | {verdict if i == 0 else ''} | {_cell(rule)} | {res} | {_cell(why)} |")
    w("")

    # ---- evidence budget
    disp = R("SELECT kind,count(*),count(*) FILTER (WHERE status='RETURNED'),count(*) FILTER (WHERE status<>'RETURNED') FROM ctl.dispatch WHERE incident=$I GROUP BY kind ORDER BY kind")
    w("## Work done")
    for kind, tot, ok, notok in disp:
        w(f"- {kind.lower()} calls: {tot} slot(s) used, {ok} returned" + (f", {notok} unsettled or unknown" if int(notok) else "") + ".")
    if not disp:
        w("- No probe or model slots were used.")
    w("")

    # ---- candidate and verification
    cand = next((_js(b) for _, _, k, _, b in events if k == "CANDIDATE_CHOSEN"), None)
    esc = next((_js(b) for _, _, k, _, b in events if k == "ESCALATION"), None)
    w("## Remediation and verification")
    if esc:
        w(f"- Escalated. Reason recorded: `{esc.get('reason')}`.")
    if cand:
        w(f"- Candidate chosen: **{cand['candidate']}** to replace **{cand['broken']}**. Rationale given: {cand.get('rationale', 'none recorded')}")
    if receipt:
        rid, digest, dec, reason, ev, issued, expires = receipt[0]
        ev = _js(ev)
        w(f"- **Verifier decision: {dec}.** {reason}")
        w(f"- Receipt `{rid}`, digest `{digest}`, issued {issued}, expires {expires}.")
        if ev.get("failed_rules"):
            w(f"- Rules failed: {', '.join(ev['failed_rules'])}.")
        mm = ev.get("mismatch")
        if mm:
            w(f"- Business mismatch recorded: {json.dumps(mm, sort_keys=True)}")
        arms = ev.get("arms") or {}
        if arms:
            w("")
            w("| Arm | Release | Offered | Failed | Timeouts | p95 (us) | Ledger discrepancies |")
            w("|---|---|---|---|---|---|---|")
            names = {"B": "B (broken release)", "C": "C (control: broken again)", "F": "F (candidate fix)"}
            for k in ("B", "C", "F"):
                a = arms.get(k)
                if a:
                    w(f"| {names[k]} | {_rel(a.get('release'))} | {a.get('offered')} | {a.get('failed')} | {a.get('timeouts')} | {a.get('p95_us')} | {a.get('discrepancies')} |")
        if ev.get("twin"):
            w("")
            w(f"Model fidelity limit stated in the receipt: {ev['twin']}.")
    elif not esc:
        w("- No verifier decision exists for this incident.")
    w("")

    # ---- action
    w("## Operator action")
    if not action:
        w("No approval was requested for this incident." if phase != "VERIFIED_REPLAY" else "Verified, but no operator approval has been recorded.")
    for aid, status, started, finished, observed, approver in action:
        w(f"- Action `{aid}` approved by `{approver}`: **{status}**. Started {started or 'never'}, finished {finished or 'n/a'}.")
        o = _js(observed)
        if o:
            w(f"  Observed at apply time: {json.dumps(o, sort_keys=True)}")
    w("")

    # ---- timeline
    w("## Timeline")
    w("| # | Time | Event | Detail |")
    w("|---|---|---|---|")
    for seq, at, kind, step, body in events:
        b = _js(body) or {}
        detail = {"DETECTED": "alarm raised", "LOCALIZED": "localized to checkout", "BASELINE": f"baseline p95 {b.get('p95_us')}us over {b.get('n')} calls",
                  "HYPOTHESIS": b.get("category", ""), "PREDICTION": b.get("rule", ""), "OBSERVATION": "evidence recorded",
                  "ASSESSMENT": "prediction assessed", "CANDIDATE_CHOSEN": b.get("candidate", ""), "ESCALATION": b.get("reason", ""),
                  "MODEL_REJECTED": f"model output rejected: {b.get('why', '')}"}.get(kind, "")
        w(f"| {seq} | {at} | {kind} | {_cell(detail)} |")
    w("")
    w("_Generated from the incident records only. No model wrote this text._")
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None, *, sql=None) -> int:
    """python -m nightwatch.postmortem <incident-id> [--out FILE]   (reads .env like the replay CLI; read-only)"""
    import argparse
    import os
    ap = argparse.ArgumentParser(prog="nightwatch.postmortem")
    ap.add_argument("incident")
    ap.add_argument("--out", help="write markdown here instead of stdout")
    a = ap.parse_args(argv)
    if sql is None:
        from nightwatch.agent.provider import load_dotenv
        from .replay.sqlio import PgSql
        load_dotenv()
        env = os.environ
        host, port, name, pw = env.get("NW_DB_HOST", "127.0.0.1"), env.get("NW_DB_PORT", "5432"), env.get("NW_DB_NAME", "nightwatch"), env["NW_ROLE_PASSWORD"]
        sql = PgSql(lambda role: f"postgresql://{role}:{pw}@{host}:{port}/{name}")
    md = build(sql, a.incident)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(md)
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
