"""python scripts/filter_run.py in.json out.json --last 2
Keeps only the incidents (and their events/hypotheses/predictions/assessments/receipts) that belong to the LAST N receipts' incident chains.
Used once to trim a run exported before export_run had its `since` filter; a pure row selection, nothing is edited."""
import argparse, json

ap = argparse.ArgumentParser(); ap.add_argument("src"); ap.add_argument("dst"); ap.add_argument("--last", type=int, required=True)
a = ap.parse_args()
d = json.load(open(a.src))
keep = {r["incident"] for r in d["receipts"][-a.last:]}
parents = {i["id"]: i.get("parent") for i in d["incidents"]}
for i in list(keep):
    while parents.get(i):
        i = parents[i]; keep.add(i)
for k in ("incidents",):
    d[k] = [x for x in d[k] if x["id"] in keep]
for k in ("events", "hypotheses", "predictions", "assessments", "receipts"):
    d[k] = [x for x in d[k] if x["incident"] in keep]
json.dump(d, open(a.dst, "w"), indent=1)
print({k: len(v) for k, v in d.items() if isinstance(v, list)})
