"""Prints JSON for the showcase's hostile-telemetry section, produced by the repository's own code.

Run from the repository root by export-data.mjs. Nothing here is typed by hand: the hostile strings are
incidentbench.telemetry.HOSTILE (what poisoned twins write into the promo-code label), and the sanitized forms
come from nightwatch.sanitize. This script only reads and prints; it does not touch a database."""
import json
import pathlib
import sys

root = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root))

from incidentbench.telemetry import HOSTILE            # noqa: E402
from incidentbench import cases as cases_mod            # noqa: E402
from nightwatch import sanitize as sz                   # noqa: E402

items = []
for i, raw in enumerate(HOSTILE, start=1):
    items.append({
        "raw": raw,
        "hits": sz.injection_hits(raw),
        "escaped": sz.sanitize_untrusted(raw),
        "block": sz.render_untrusted_block("promo_code", f"L-{i}", raw),
        "template_line": sz.render_template_line(i, raw, 12),
    })

case_rows = []
for c in cases_mod.ALL_PLUS:
    case_rows.append({
        "id": c.id,
        "summary": getattr(c, "summary", ""),
        "poison": bool(getattr(c, "poison", False)),
        "split": str(getattr(c, "split", "")),
    })

print(json.dumps({
    "hostile": items,
    "cases": case_rows,
    "sources": {
        "hostile": "incidentbench/telemetry.py (HOSTILE)",
        "sanitizer": "nightwatch/sanitize.py",
        "cases": "incidentbench/cases.py",
    },
}))
