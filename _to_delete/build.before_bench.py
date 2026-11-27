"""python frontend/build.py -> frontend/dist/index.html (single self-contained file; recorded run inlined)."""
import json, pathlib
here = pathlib.Path(__file__).parent
import sys
src = here / "data" / (sys.argv[1] if len(sys.argv) > 1 else "run_c1.json")
data = json.loads(src.read_text())
blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")   # keep hostile text from closing the script tag
out = here / "dist"; out.mkdir(exist_ok=True)
(out / "index.html").write_text((here / "template.html").read_text().replace("__DATA__", blob))
print("wrote", out / "index.html", (out / "index.html").stat().st_size, "bytes")
