"""Print what the real model proposes for the 'hypothesize' task and how the validator/ranker would treat it.
Makes 3 model calls. Never prints keys. Run from the repo root: python scripts\\debug_hypotheses.py"""
import json, sys
sys.path.insert(0, ".")
from nightwatch.agent import provider, reasoning, probes

prov = provider.from_env()
payload = {"incident": {"service": "shop", "route": "/checkout", "onset": "2026-01-01T00:00:00Z"},
           "error_groups": ["code=500: 61 errors of 380 requests (16%)", "code=200: 319 requests"],
           "categories": list(reasoning.CATEGORIES)}
ok = 0
N = 6
for n in range(N):
    raw = prov.complete("hypothesize", payload)
    print(f"===== call {n+1} raw model output =====")
    print(raw[:600].replace(chr(10), ' ') + ' ...')
    try:
        specs = reasoning.validate_hypotheses(raw)
    except Exception as e:
        print(">>> VALIDATOR REJECTED:", e)
        continue
    ok += 1
    for h in specs:
        lins = sorted({probes.PROBES[p.probe]["lineage"] for p in h.predictions})
        print(f">>> {h.category}: lineages={lins} necessary={[ (p.probe,p.rule,p.necessary) for p in h.predictions]}")

print(f'\nVALID {ok} of {N} first answers (the benchmark also gets one repair attempt)')
