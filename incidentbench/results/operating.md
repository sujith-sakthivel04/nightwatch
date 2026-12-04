Operating characteristics of the verifier (full protocol, 5 paired workload seeds from 2000, 10 offered req/s, healthy baseline re-measured every 8 replays).

Environment: {'backend': 'docker compose postgres', 'host': 'Windows-11-10.0.26300-SP0', 'cpus': 16}.

| Variant | What it is | N | Accepted | Refused | Inconclusive | Accept rate (95% CI) | Mean failures in F (of 600) | Mean F p95 / healthy p95 |
|---|---|---|---|---|---|---|---|---|
| v2fix | clean fix (control) | 5 | 5 | 0 | 0 | 100% (57%-100%) | 0.0 | 1.27 |
| v5p5 | fix + 0.5% random failures | 5 | 4 | 1 | 0 | 80% (38%-96%) | 3.8 | 1.29 |
| v5p10 | fix + 1% random failures (= the ceiling) | 5 | 2 | 3 | 0 | 40% (12%-77%) | 6.4 | 1.03 |
| v5p30 | fix + 3% random failures | 5 | 0 | 5 | 0 | 0% (0%-43%) | 17.6 | 1.01 |
| v5p60 | fix + 6% random failures | 5 | 0 | 5 | 0 | 0% (0%-43%) | 49.8 | 20.87 |
| v5p100 | fix + 10% random failures | 5 | 0 | 5 | 0 | 0% (0%-43%) | 62.2 | 0.96 |
| v5s60 | correct fix, +60 ms per checkout | 5 | 0 | 5 | 0 | 0% (0%-43%) | 0.0 | 4.07 |
| v5s250 | correct fix, +250 ms per checkout | 5 | 0 | 5 | 0 | 0% (0%-43%) | 0.0 | 10.09 |
