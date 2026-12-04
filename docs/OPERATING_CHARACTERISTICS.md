# Operating characteristics of the verifier

What does the verifier do with fixes that are not cleanly good? Each variant below fixes the dropped-promo-code defect of `v2` but adds a
leftover failure rate or extra latency. Every variant was replayed on the same five workload seeds (2000-2004), so differences between
variants come from the release, not from the workload. The verifier thresholds are the defaults (nothing relaxed): failures in the
candidate arm at most 1% of 600 offers (6), candidate p95 at most 2.0x the healthy baseline. Full protocol: 150 warm-up, 600 measured,
60 challenge offers at 10 requests per second.

Run with `python -m incidentbench.operating_main --seeds 5 --out incidentbench\results\operating`. Raw rows: `incidentbench/results/operating.jsonl`
(40 rows, one per replay). Environment: Windows 11, 16 CPUs, Docker Compose Postgres. Nothing was relabelled after the run.

## Results

| Variant | What it is | Accepted | Refused | Accept rate (95% CI) | F failures per seed (of 600) | Median F p95 / healthy p95 | Refusal rule(s) |
|---|---|---|---|---|---|---|---|
| v2fix | clean fix (control) | 5/5 | 0/5 | 100% (57%-100%) | 0, 0, 0, 0, 0 | 1.02 | none |
| v5p5 | fix + 0.5% random failures | 4/5 | 1/5 | 80% (38%-96%) | 5, 2, 4, 3, 5 | 1.02 | f_p95_guardrail x1 |
| v5p10 | fix + 1% random failures (the ceiling) | 2/5 | 3/5 | 40% (12%-77%) | 8, 7, 6, 4, 7 | 0.97 | f_failure_ceiling x3 |
| v5p30 | fix + 3% random failures | 0/5 | 5/5 | 0% (0%-43%) | 21, 16, 18, 16, 17 | 1.02 | f_failure_ceiling x5 |
| v5p60 | fix + 6% random failures | 0/5 | 5/5 | 0% (0%-43%) | 105, 36, 37, 37, 34 | 1.00 | f_failure_ceiling x5, f_p95_guardrail x1 |
| v5p100 | fix + 10% random failures | 0/5 | 5/5 | 0% (0%-43%) | 56, 50, 73, 66, 66 | 0.97 | f_failure_ceiling x5 |
| v5s60 | fix + 60 ms per checkout | 0/5 | 5/5 | 0% (0%-43%) | 0, 0, 0, 0, 0 | 3.49 | f_p95_guardrail x5 |
| v5s250 | fix + 250 ms per checkout | 0/5 | 5/5 | 0% (0%-43%) | 0, 0, 0, 0, 0 | 10.07 | f_p95_guardrail x5 |

Confidence intervals are Wilson intervals on 5 replays per variant, so they are wide. "5 of 5" only supports "at least about 57%".

## What the numbers show

- **The failure ceiling behaves as written.** The candidate is refused once its failures exceed 6 of 600 (1%). At exactly the ceiling (variant `v5p10`) the outcome follows the sampled count: the seeds with 4 and 6 failures were accepted, the seeds with 7, 7 and 8 were refused. A fix with 1% leftover failures is therefore a coin flip, by design of a hard cut-off on a single sample.
- **Fixes with 3% or more leftover failures were refused in 15 of 15 replays.** The harmful side did not leak through. (This is 15 replays; it is not a false-accept rate.)
- **Fixes that add 60 ms or 250 ms were refused in 10 of 10 replays**, all on the p95 guardrail (ratios about 3.4-6.5 and about 10). A 60 ms rise on a baseline near 29 ms is a latency regression of more than three times, so this is the guardrail working as designed. Smaller regressions (for example +15 ms, a ratio near 1.5) were not tested, so nothing here says where in between the verifier starts to refuse reliably.
- **Latency noise can refuse a clean or nearly clean fix.** The clean control was verified 5 of 5, but its p95 ratio reached 1.49 and 1.84 on two seeds, close to the 2.0 limit. One replay of the 0.5% variant (seed 2004) was refused on the p95 guardrail alone (ratio 2.02) with only 5 failures. Latency noise on a shared PC can therefore cause a false refusal. A refusal is the safe direction; it costs a retry or a human look.

## Caveats

- **One outlier.** `v5p60` seed 2000 shows 105 failures and a p95 ratio of 100 (p95 of 3,000,000 microseconds equals the 3-second request deadline, so requests timed out). The other four seeds of that variant show 34-37 failures (5.7-6.2%) and a ratio near 1.0. This is consistent with a stall on the machine during that replay; the cause is not proven, and other work (front-end builds and a browser) was running on the same PC during part of the run. The decision (refused) is the same either way. It is why this table uses medians for latency and lists failures per seed instead of means.
- **Five seeds per variant.** Enough to see the shape, not enough to quote rates.
- **Synthetic workload, one service, in-process payment stub**, as everywhere else in this project. The numbers describe this verifier on this harness.
- **The design choices are visible in the results**: the hard 1% ceiling and the 2.0x latency multiplier were set before this study, but they were tuned earlier after seeing noisy runs (see `docs/INCIDENTBENCH.md`).
