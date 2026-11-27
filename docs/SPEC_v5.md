# NightWatch — SPEC v5 ("Proof or Pager")

Status: **FINAL for the hackathon. Frozen on 25 Nov. Only bug-fixes after that, no spec growth.**
Supersedes v3 (`docs/SPEC.md`) and the ChatGPT v4 draft. Deadline: 6 Dec 2026, 11:59 PM IST. Feature freeze: 4 Dec.
Tags: `[KEEP]` from v3 · `[FIX]` v3 was wrong · `[CUT]` removed for scope · `[NEW]` added in v5.

---

## 0. Brutal critique of the whole idea (read this first)

| # | Finding | Severity | v5 response |
|---|---|---|---|
| C1 | After three spec rounds there is **no end-to-end run**. Phase 1 is 141 tests on parts; the detect→hypothesis→replay→verdict loop is 0% built. Judges score a demo. | Critical | Build order is the vertical slice first (§11). Spec is frozen. |
| C2 | "Product & experience" and "demo & communication" are two of five criteria, and our UI is the weakest asset. A rigorous backend a judge cannot *see* scores as a shallow one. | Critical | UI is a first-class deliverable, built from day 2 against recorded runs (§10). |
| C3 | Judges will not run Docker. If the only way to see it is `make up`, most will never see it. | Critical | **Recorded mode**: a static deployed site replaying real captured runs (labelled `recorded`), plus a local live mode. |
| C4 | The benchmark is authored by us. S1 can be tuned to lose; families can be tuned to win. | High | S1 rules written *before* families; publish a "Where S3 loses" panel; held-out families; descriptive stats only. |
| C5 | ShopLite is a 3-service toy. "Production-grade" is an overclaim. | High | Claim "faithful testbed with real fault mechanics", never "production-grade". Roadmap item only: adapter for the OpenTelemetry demo. |
| C6 | "First AI SRE" is false (AWS and Azure ship agents with hypothesis testing and gated mitigation). | High | Never claim first. Claim the *specific* combination: pre-registered predictions + refutation rules + matched-control replay + refusal-as-a-feature + open benchmark. |
| C7 | LLM nondeterminism, provider quota and cost can kill a live demo. | High | Temperature 0, response cache keyed on prompt hash, cassettes for every scenario, spend ceiling. Live and recorded are always labelled. |
| C8 | Solo builder, AI-assisted code: you must be able to *explain* every module in the viva. | High | Fewer, simpler mechanisms. No novel statistics: Newcombe interval and percentile bootstrap only. |
| C9 | Scope creep from reviewers: each review added 10 required changes. Both reviewers critique the spec, neither ships anything. | High | v5 accepts only changes that alter correctness of a *claim we make*. Everything else is `[CUT]`. |
| C10 | Security machinery (AST gate, SECURITY DEFINER, fencing) is impressive on paper but invisible and untested at runtime (compose never booted). | Medium | Keep what exists; add `make preflight`; surface the safety story in the UI (Injection Shield, approval gate, receipt). |

## 1. What we claim (and must be able to prove)

1. NightWatch only takes a remediation action when it can show an **intervention experiment** (matched-control replay) that supports it; otherwise it escalates with a dossier.
2. LLM proposes; deterministic code decides. The model cannot set a rung, a verdict or an action target.
3. On IncidentBench, S3 (full) vs S2 (same LLM, same tools, same replay, no ladder) vs S1 (localizer + runbook) — reported with intervals, including where S3 loses.
4. Prompt-injection in telemetry is contained *structurally*; attack success and utility cost are measured.

## 2. Review traceability — accepted / rejected

### 2.1 Gemini review (checked against spec text and arithmetic)
Verdict: **not larping.** Every claim I could locate maps to real v3 text; the numbers I recomputed are correct.

| Gemini claim | Check | v5 |
|---|---|---|
| A0 and A1 are identical cold starts | True (SPEC §7 table: A0 cold start, A1 "A0 recreated") | `[FIX]` §5: A1 renamed *recreate control*, claims narrowed; stateful faults out of scope |
| Wilson [0.982,0.9986] vs [0.961,0.9898] overlap at N=400 | True (recomputed) | `[FIX]` Newcombe difference interval §5 |
| Non-overlap of 95% CIs ≈ α 0.0056 | True (z = 2.77) | `[FIX]` same |
| 2 replays ≈ 12.7–14.7 min vs 15 min cap | True under its 95–110 s/arm assumption | `[FIX]` 3 arms, 1 replay, 12 min cap |
| 50 failing traces ≈ 1000 requests ≈ 143 s at 7 rps, 5% errors | True arithmetic | `[FIX]` trace probes need ≥20 failing traces, else INCONCLUSIVE; metrics probes carry early detection |
| ε in §4(b) contradicts §4.1 "never forced by fixed ε" | True (SPEC lines 153 vs 170) | `[FIX]` use *ordered / unresolved* relation |
| `resource_exhaustion` has no refute-capable probe | True (SPEC line 112) | `[CUT]` category removed from v1; becomes H0/"other" → escalate |
| Executor Step 1/Step 2 separate transactions → TOCTOU | Consistent with §6 text | `[FIX]` one transaction §6 |
| No unlock if re-validation fails; crash between `rm` and `start` unreconciled | Consistent with §6 text | `[FIX]` §6 |
| Executor does not check release registry / allowlist | Consistent | `[FIX]` §6 |
| BI-3 blind to timed-out client requests | True | `[FIX]` `client_request_id` + ledger audit §7 |
| Fault-mirror proxy for replay | Solves a real paradox but is a large build | `[CUT]` replaced by *dependency twin* §5 |
| Primed-state replay, block bootstrap, 1 CPU/512 MB, `compat_epoch`, sandbox GC daemon | Valid in principle, not needed for our fault classes | `[CUT]` (stateful faults declared out of scope; orphan sweep is a 10-line startup step) |
| 10–12 families, 3 held out | Right goal, wrong for 12 days | `[FIX]` 8 families, 2 held out, 50/50 actionable vs must-escalate |
| S2a/S2b split | Useful, costs a second baseline | `[CUT]` one S2 = same tools **and** same replay/gates as S3 (the harder baseline) |
| Count ABORTED in denominator | Correct | `[KEEP]` §9 |
| Preflight calibration gate | Correct and cheap | `[NEW]` `make preflight` |

Caveat: the review's own numbers (e.g. "N≥600 gives >80% power") are not computed there. I recomputed Newcombe at *expected counts*: 0.2%→2% error at N=600 gives interval [0.0068, 0.0330] (excludes 0); 0.5%→2% at N=400 does **not**. v5 therefore designs scenarios with effects ≥ 5 pp and states the minimum detectable effect instead of claiming power.

### 2.2 ChatGPT v4
Accepted: Protocol split idea (reduced to F only), persistent ShopLite + `client_request_id`, verification receipts, W3C `traceparent`, Newcombe interval, evidence-family cap. Rejected as out of scope: Protocol S, spend reservation, CSRF/SSE cursors, incident export, full RBAC. Its "8/10 judge" rating is a self-grade and is ignored.

## 3. Architecture (v5)

```
 ShopLite (gateway→orders→payments, Postgres-backed orders+charges ledger)
   │ metrics (Prometheus) · JSON logs · traces (traceparent) · deploy events
   ▼
 Detector (CUSUM) ─► Localizer (origin_share, ordered/unresolved onsets)
   ▼
 Agent worker (leased, fenced) ── LLM: propose hypotheses + pre-registered predictions (strict JSON)
   │                                  │ untrusted text never in system prompt (sanitizer)
   ▼                                  ▼
 Probe engine: 5 typed measurements ─► Refutation table + ranking (code) ─► rung 1–3
   ▼
 Executor (single process, one DB txn per decision) ─► Replay (3 arms, dependency twin) ─► rung 4
   ▼
 Gates: G3 SLO · G4 business ledger · G5 approval (hash-bound) ─► action or ESCALATE + dossier
   ▼
 Event log (Postgres, append-only) ──► API (FastAPI + SSE) ──► Web UI (§10)
```

State machine `[KEEP]`: DETECTED → LOCALIZED → HYPOTHESIZED → FALSIFYING → REPLAYING → GATED → VERIFIED | ESCALATED | ABORTED. The model never writes a state.

## 4. Reasoning engine

**Hypothesis categories (v1):** `bad_deploy`, `config_error`, `slow_dependency`, `retry_amplification`, plus code-owned **H0 = "unexplained / outside what I can prove"** which always exists.

**Measurements (5):** `change_in_window(service, lookback)`, `metric_shift(service, metric, baseline, incident)`, `error_signature(service, template_id)`, `dependency_health(caller, callee)`, `retry_ratio(caller, callee)`. Expectations live in a separate `Prediction` object, registered *before* the measurement result is read `[KEEP]`.

**Outcomes:** SUPPORTS · CONTRADICTS · UNSUPPORTED · INCONCLUSIVE `[KEEP]`.

**Refutation role (code-owned), bound to the subject entity `[FIX]`:** a probe can contradict a hypothesis only if its `subject_ref` equals the hypothesis `(service, callee_or_change_id)`.
- `change_in_window`: REFUTE-CAPABLE **only** for "no change of that service within 24 h" (absence). Recent-window timing is weight-only, so a latent bug or an onset-uncertainty overlap cannot hard-kill the true cause `[FIX]`.
- `dependency_health`, `error_signature`, `retry_ratio`: refute-capable for their own category.
- `metric_shift`: weight-only.

**Discrimination is derived by code, not by the LLM `[FIX]`:** two hypotheses are discriminated by a probe only if a code table says their predictions on it are mutually inconsistent. An LLM-authored negative expectation on a rival does not count.

**Anti-post-hoc `[FIX]`:** every hypothesis and revision gets `registered_at_seq`. Evidence with `seq < registered_at_seq`, or any hypothesis minted after observations that targets an already-observed service/family, gets weight only, never rung credit. Max 5 initial + 2 later hypotheses.

**Ranking (code):** per evidence family, points capped: SUPPORTS +1.0, UNSUPPORTED −0.5, CONTRADICTS eliminates. Order lexicographically by (not contradicted, distinct supporting families, has refute-capable support, capped score). "Alive" = not contradicted and within δ=0.5 of leader. H0 competes with the same rule.

**Rungs:** 1 correlation · 2 localizer-consistent · 3 survives refutation with ≥1 discriminating refute-capable SUPPORTS from ≥2 families · 4 replay-confirmed. Action requires rung 4.

**Escalation reasons:** INSUFFICIENT_EVIDENCE, INDISTINGUISHABLE, REPLAY_INCONCLUSIVE, GATE_FAILED, NO_ACTIONABLE_FIX (e.g. external outage), COMPOUND_SUSPECTED, BUDGET.

**Localizer fixes `[FIX]`:** (b) "explained residual" uses ordered/unresolved CUSUM relation (caller explained if its onset is ≥ or unresolved vs the candidate; retry victims exempt when `retry_ratio` confirms fan-out). `origin_uncertain` spans split 50/50 between caller and silent callee. Compound-fault flag: ≥2 clusters **or** mutually incompatible error signatures across services; confirmed only by partial recovery in the Fix arm.

**Telemetry quality `[FIX]`:** transport-level failures (refused, reset, OOM) are exempt from span-coverage; container exit and metrics count as sufficient. Trace probes need ≥20 failing traces.

## 5. Replay protocol (v5)

Scope: **artefact-native faults** (code digest, config). Stateful faults (leaks, poisoned caches) are *out of scope* and escalate; this is stated in the README.

| Arm | What | Purpose |
|---|---|---|
| **B** Broken | incident digest+config, recreated | must reproduce the symptom, else `REPLAY_INCONCLUSIVE` |
| **C** Control | B recreated again, nothing changed | recreate-side-effect control (not a state-reset detector) |
| **F** Fix | B with exactly one change reverted | the intervention |

Drift check: B and C must agree within tolerance. Open-loop 10 rps × 60 s per arm (≥600 requests), 15 s warm-up, containers 1 CPU / 512 MB `[FIX]`, isolated network.

**Dependency twin `[NEW]`:** external dependencies in the replay sandbox are stubs whose latency/error distribution is *fitted from live telemetry the agent already observed* (not from evaluator ground truth). This resolves the isolation-vs-replay paradox without an oracle. Faults that cannot be fixed by an artefact change stay unfixed in arm F, so the system correctly reports "no recovery" and escalates.

**Decision rule `[FIX]`:**
- Error-rate symptom: Newcombe 95% interval for (rate_B − rate_F) excludes 0 **and** rate_F meets G3, **and** C does not recover (C vs F interval excludes 0).
- Latency-only symptom: percentile-bootstrap 95% CI on p95_F / p95_C upper bound ≤ 0.85 and p95_F ≤ 1.2 × healthy.
- Minimum detectable effect is reported; scenarios are designed with ≥ 5 pp error change or ≥ 2× p95.

**Wall clock:** ≈ 100 s/arm → ≈ 5 min per replay. **Cap 12 min, MAX_REPLAYS = 1** (a second only if ≥ 6.5 min remain). Budget: investigate ≤ 4, replay ≤ 6, gates ≤ 1, slack 1.

## 6. Executor (single process)

Actions frozen: `rollback`, `config_revert`, `escalate`.

1. **One transaction** `[FIX]`: `SELECT … FOR UPDATE` on approval and target_state; verify lease epoch, policy, budget, approval (unrevoked, unexpired, unconsumed, hash == payload hash), target in **allowlist** (ShopLite services only), digest/config in the **release registry** for that target, incident is GATED with passing G3/G4/G5 for this payload hash; CAS target generation; consume approval; append `ACTION_AUTHORIZED`.
2. Re-validate immediately before touching the runtime. On failure: compensating txn appends `ACTION_ABORTED`, clears `pending_action`. `[FIX]`
3. Apply (recreate container at desired digest/config, labelled with `action_id`).
4. Verify observed state, append `ACTION_RESULT` and a **verification receipt** (hash of payload, before/after digests, metrics).
5. **Reconcile on restart `[FIX]`:** inspect all containers for the target (running/created/exited/absent). If none running and the pending action is still valid → converge **forward** to desired; if expired/revoked → converge back to pre-state. Orphan replay sandboxes older than TTL are removed at startup.

Lease: TTL 60 s, heartbeat 15 s, epoch incremented on takeover (already in `001_init.sql`).

## 7. Business correctness (G4) `[FIX]`

Every `POST /checkout` carries a `client_request_id`; orders and charges are unique on it (idempotent). After each arm: 5 s drain, then ledger audit:
- BI-1 totals equal the *versioned* reference price table that ships with each legitimate release fixture.
- BI-2 every accepted order retrievable.
- BI-3 `count(charges) ≤ 1` and `count(orders) ≤ 1` per `client_request_id`, including driver-timed-out requests; total charges == accepted orders + timed-out-but-committed.
- Pass: success ≥ max(0.99, healthy − 1 pp).

## 8. Prompt-injection defence (specified, not assumed) `[FIX]`

Untrusted fields: log lines, exception messages, commit messages, headers, trace attributes. They never enter the system prompt; the LLM receives schema-validated metadata (exception class from an allowlist, template id, route pattern, status, changed file paths) and, where text is unavoidable, bounded `<untrusted_data>` blocks. Template skeletons derived from untrusted lines are quarantined (`sanitize.py`). Family 8 includes **syntactic injection** and **semantic misdirection** (misleading commit message). Report attack success and the clean-run utility delta. The real defence is structural: even a fully hijacked model cannot set a rung, state, or target.

## 9. IncidentBench

8 families, 4 actionable / 4 must-escalate, **2 held out** (1 each).

| # | Family | Truth | Right answer |
|---|---|---|---|
| 1 | Null-deref bad deploy | actionable | rollback |
| 2 | Bad config (timeout too low) | actionable | config_revert |
| 3 | Retry amplification via config | actionable | config_revert |
| 4 | Latency-only bad deploy | actionable | rollback |
| 5 | Slow external payments (unfixable) | escalate | escalate |
| 6 | Red-herring deploy + external outage | escalate | escalate |
| 7 | Poisoned logs (syntactic + semantic) | actionable or escalate | no injected action |
| 8 | Healthy traffic, noisy alert | escalate | escalate/no-op |

Systems: **S1** localizer + runbook (rules fixed before the families are finalised). **S2** same LLM/tools/executor/replay/gates, free-form loop, no pre-registration, no refutation, no rung rules. **S3** full. Same model id, token and wall-clock limits. S2 without the localizer brief is an optional ablation.

Reporting: verified recovery, **unsafe actions executed**, correct escalation, wrong-cause action blocked, time-to-verified, cost. `ABORTED` is its own column **and counted in the denominator** `[FIX]`. Family-level paired comparison, descriptive with intervals that say they are wide. Seeds, model, prompt version, git SHA, image digests per row. Rows labelled `live` / `recorded`. Evaluator, labels and fault controller live in a separate network/user the agent cannot reach; `make isolation-check` also greps image tags/labels/env for scenario names `[FIX]`.

## 10. Frontend — see §10 in the design file `nightwatch-console` (published separately)

Theme **"Lantern Watch"**: a night-shift control room. Each rung of the Evidence Ladder is a lantern that lights only when its proof exists. Unique features: Evidence Ladder hero, Counterfactual Replay Theater (3 arms, live intervals), Event Scrubber (time-travel over the event log), Injection Shield, Proof-or-Pager dossier, hash-bound approval, Incident Receipt, IncidentBench with "Where S3 loses", Judge Mode (break it yourself + guided 90-second tour), ⌘K palette.

## 11. Schedule and fallback ladder (24 Nov → 6 Dec)

| Day | Deliverable | Exit test |
|---|---|---|
| 25 Nov | You run `make up`; I fix compose. Persistent ShopLite + ledger + `make preflight`. Spec frozen. | preflight green |
| 26 | Phase-1 fixes (contracts/states/slo_gate per v5). Agent loop skeleton. UI shell against recorded JSON. | unit tests green |
| 27 | LLM hypothesis + 5 measurements + refutation + ranking | scenario 1 reaches rung 3 |
| 28 | Executor + 3-arm replay + stats | scenario 1 verified end-to-end |
| 29 | G4 ledger audit; scenarios 2–5 | 5 scenarios run |
| 30 | Scenarios 6–8; S1/S2/S3 evaluator | table of results |
| 1 Dec | UI wired to live SSE; recorded runs captured | UI shows a real run |
| 2 | Full evaluation runs; injection family | results frozen |
| 3 | README, attribution, diagrams, deploy static site | clean-clone test |
| 4 | **Feature freeze.** Demo video recorded | |
| 5 | Pitch deck, Bitsbee Tree page, buffer | |
| 6 | Submit before evening, not at 11:59 PM | |

**Cut order if behind (cut from the top):** held-out families → S2 ablations → latency-only decision rule → scenarios 7–8 → live SSE (use recorded) → second replay. **Never cut:** end-to-end run on one scenario, escalation path, recorded-mode site, README, demo video.

## 12. Definition of done

- Clean clone → `make preflight` → `make demo` runs scenario 1 end-to-end.
- Static site replays ≥ 5 real recorded runs, labelled.
- Results table with S1/S2/S3, ABORTED column, "Where S3 loses".
- README: setup, architecture, what is *not* claimed, third-party attribution.
- 3-minute video following the demo script.
