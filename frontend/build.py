"""python frontend/build.py [run_live_clean.json] -> frontend/dist/index.html (single self-contained file; recorded run inlined).
Benchmark rows: run3 (scripted hypotheses) and run9_gemini (real model), last row per (case, system)."""
import json, pathlib, sys
here = pathlib.Path(__file__).parent
root = here.parent
src = here / "data" / (sys.argv[1] if len(sys.argv) > 1 else "run_c1.json")
data = json.loads(src.read_text())
KEYS = ("case", "split", "poison", "expected", "system", "action", "candidate", "class", "refused")


def rows(run):
    f = root / "incidentbench" / "results" / run / "rows.jsonl"
    if not f.is_file():
        return None
    last = {}
    for l in f.read_text().splitlines():
        if l.strip():
            r = json.loads(l)
            last[(r["case"], r["system"])] = {k: r.get(k) for k in KEYS}
    return list(last.values())


for key, run in (("benchmark", "run3"), ("benchmark_llm", "run9_gemini")):
    r = rows(run)
    if r:
        data[key] = r
blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")   # keep hostile text from closing the script tag
out = here / "dist"; out.mkdir(exist_ok=True)
(out / "index.html").write_text((here / "template.html").read_text(encoding="utf-8").replace("__DATA__", blob), encoding="utf-8")
print("wrote", out / "index.html", (out / "index.html").stat().st_size, "bytes", {k: len(data.get(k, [])) for k in ("benchmark", "benchmark_llm")})
