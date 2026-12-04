# Incident postmortem `860394af`

**Outcome:** VERIFIED_REPLAY: a candidate fix was verified by replay.  
**Opened:** 2026-12-02 16:26:22.258074+00:00  |  **Lease epochs used:** 1 (more than 1 means a worker was replaced)  |  **Events:** 27  

**Log integrity:** all 27 events re-hash correctly; the hash chain is intact.

## What happened
- Error-rate change detected: onset 2026-11-25T10:01:20+00:00, alarm 2026-11-25T10:01:20+00:00 (baseline mean 0.0000, sd 0.0100).
- Localized to shop /checkout. Errors by promo code: -: 8/80 errors, SAVE10: 4/40 errors, VIP20: 4/40 errors, WELCOME5: 4/40 errors.

## Hypotheses considered
Predictions were registered before any evidence was observed; each row is judged by fixed rules, not by the model.

| Hypothesis | Verdict | Prediction | Result | Why |
|---|---|---|---|---|
| bad_deploy: A recent deployment introduced a regression causing checkout errors. | survives | deploys_between.exists | SUPPORTS | 1 matching change(s) in window |
|  |  | error_concentration.contrast | SUPPORTS | worst_group_rate=0.100 rest_rate=0.000 gap=0.100 z=7.9 need gap>=0.1 and z>=3.0 |
| config_error: A configuration change caused failures during checkout processing. | eliminated | deploys_between.exists | CONTRADICTS | no matching change in window |
|  |  | error_concentration.contrast | UNSUPPORTED | worst_group_rate=0.100 rest_rate=0.100 gap=0.000 z=0.0 need gap>=0.1 and z>=3.0 |
| slow_dependency: A slow downstream dependency is causing checkout latency and failures. | eliminated | latency_window.p95_ratio_ge | CONTRADICTS | p95_ratio=1.00 need >= 1.5 |
| retry_amplification: Client retries are amplifying traffic and causing checkout errors. | eliminated | attempt_amplification.share_ge | CONTRADICTS | retried_share=0.000 need >= 0.05 |

## Work done
- model calls: 2 slot(s) used, 2 returned.
- probe calls: 8 slot(s) used, 8 returned.

## Remediation and verification
- Candidate chosen: **v1ok** to replace **v6**. Rationale given: v1ok is designated for rollbacks, making it the safest choice to mitigate the bad_deploy hypothesis.
- **Verifier decision: VERIFIED_REPLAY.** ALL_CHECKS_PASSED
- Receipt `1efea295-c93f-4636-950e-9d32acb17efd`, digest `5f9bd97627c74c16924fffc7cf15a411e48b097e53ed188e65e5425380d68aa0`, issued 2026-12-02 16:35:18.730336+00:00, expires 2026-12-02 17:35:18.730336+00:00.

| Arm | Release | Offered | Failed | Timeouts | p95 (us) | Ledger discrepancies |
|---|---|---|---|---|---|---|
| B (broken release) | v6 | 600 | 57 | 0 | 28468 | 0 |
| C (control: broken again) | v6 | 600 | 57 | 0 | 28011 | 0 |
| F (candidate fix) | v1ok | 600 | 0 | 0 | 32170 | 0 |

Model fidelity limit stated in the receipt: not_modelled: payment dependency is an in-process stub with fixed latency.

## Operator action
Verified, but no operator approval has been recorded.

## Timeline
| # | Time | Event | Detail |
|---|---|---|---|
| 1 | 2026-12-02 16:26:22.262951+00:00 | DETECTED | alarm raised |
| 2 | 2026-12-02 16:26:22.274682+00:00 | LOCALIZED | localized to checkout |
| 3 | 2026-12-02 16:26:22.293865+00:00 | BASELINE | baseline p95 26000us over 600 calls |
| 4 | 2026-12-02 16:26:44.858814+00:00 | HYPOTHESIS | bad_deploy |
| 5 | 2026-12-02 16:26:44.863141+00:00 | PREDICTION | deploys_between.exists |
| 6 | 2026-12-02 16:26:44.866724+00:00 | PREDICTION | error_concentration.contrast |
| 7 | 2026-12-02 16:26:44.870195+00:00 | HYPOTHESIS | config_error |
| 8 | 2026-12-02 16:26:44.875159+00:00 | PREDICTION | deploys_between.exists |
| 9 | 2026-12-02 16:26:44.878414+00:00 | PREDICTION | error_concentration.contrast |
| 10 | 2026-12-02 16:26:44.881840+00:00 | HYPOTHESIS | slow_dependency |
| 11 | 2026-12-02 16:26:44.885129+00:00 | PREDICTION | latency_window.p95_ratio_ge |
| 12 | 2026-12-02 16:26:44.888544+00:00 | HYPOTHESIS | retry_amplification |
| 13 | 2026-12-02 16:26:44.892540+00:00 | PREDICTION | attempt_amplification.share_ge |
| 14 | 2026-12-02 16:26:44.905538+00:00 | OBSERVATION | evidence recorded |
| 15 | 2026-12-02 16:26:44.919955+00:00 | OBSERVATION | evidence recorded |
| 16 | 2026-12-02 16:26:44.934239+00:00 | OBSERVATION | evidence recorded |
| 17 | 2026-12-02 16:26:44.948844+00:00 | OBSERVATION | evidence recorded |
| 18 | 2026-12-02 16:26:44.962695+00:00 | OBSERVATION | evidence recorded |
| 19 | 2026-12-02 16:26:44.976051+00:00 | OBSERVATION | evidence recorded |
| 20 | 2026-12-02 16:26:44.981961+00:00 | ASSESSMENT | prediction assessed |
| 21 | 2026-12-02 16:26:44.986216+00:00 | ASSESSMENT | prediction assessed |
| 22 | 2026-12-02 16:26:44.989766+00:00 | ASSESSMENT | prediction assessed |
| 23 | 2026-12-02 16:26:44.993179+00:00 | ASSESSMENT | prediction assessed |
| 24 | 2026-12-02 16:26:44.996626+00:00 | ASSESSMENT | prediction assessed |
| 25 | 2026-12-02 16:26:45.000066+00:00 | ASSESSMENT | prediction assessed |
| 26 | 2026-12-02 16:27:06.031292+00:00 | CANDIDATE_CHOSEN | v1ok |
| 27 | 2026-12-02 16:27:06.040796+00:00 | EXPERIMENT_PLANNED |  |

_Generated from the incident records only. No model wrote this text._
