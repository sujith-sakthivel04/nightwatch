"""python frontend/build_site.py [run_live_clean.json] -> frontend/dist/site.html (single self-contained file, no external fonts/scripts).
Inlines the recorded live run plus benchmark rows (last row per (case, system)) from run3, run9_gemini and run10_contrast."""
import json, pathlib, sys
here = pathlib.Path(__file__).parent
root = here.parent
src = here / "data" / (sys.argv[1] if len(sys.argv) > 1 else "run_live_clean.json")
run = json.loads(src.read_text(encoding="utf-8"))
KEYS = ("case", "split", "poison", "expected", "system", "action", "candidate", "class", "refused")


def rows(name):
    f = root / "incidentbench" / "results" / name / "rows.jsonl"
    if not f.is_file():
        return []
    last = {}
    for l in f.read_text(encoding="utf-8").splitlines():
        if l.strip():
            r = json.loads(l)
            last[(r["case"], r["system"])] = {k: r.get(k) for k in KEYS}
    return list(last.values())


rec = {r["decision"]: r for r in run["receipts"]}
data = {
    "arms": {"v1r": rec["REFUSED"]["evidence"]["arms"], "v2fix": rec["VERIFIED_REPLAY"]["evidence"]["arms"]},
    "mismatch": rec["REFUSED"]["evidence"]["mismatch"],
    "healthy": {"v1r": rec["REFUSED"]["evidence"]["healthy"]["p95_us"], "v2fix": rec["VERIFIED_REPLAY"]["evidence"]["healthy"]["p95_us"]},
    "protocol": run["meta"]["protocol"],
    "runs": {"run3": rows("run3"), "run9": rows("run9_gemini"), "run10": rows("run10_contrast")},
}
blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
out = here / "dist"; out.mkdir(exist_ok=True)
html = (here / "site.html").read_text(encoding="utf-8").replace("__DATA__", blob)
(out / "site.html").write_text(html, encoding="utf-8")
print("wrote", out / "site.html", len(html), "bytes", {k: len(v) for k, v in data["runs"].items()})
