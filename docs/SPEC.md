# NightWatch v2 — Hardened Specification (the "Evidence Ladder")

Status legend used throughout: **[built]** = implemented and covered by tests in this repo today;
**[spec]** = specified here, implemented in a later phase. Numbers in this document are the numbers
in the code (tests pin them), so the spec cannot silently drift.

---

## 0. The core rule

The LLM proposes. Code decides. No verdict is accepted unless it reaches a required rung of the evidence ladder.

| Rung | Meaning | Produced by |
|---|---|---|
| 1 | Correlation | log / metric queries |
| 2 | Temporal + topological consistency | localizer (deterministic) |
| 3 | Rivals eliminated by pre-registered predictions | falsification engine |
| 4 | Counterfactual intervention resolves the symptom | canary replay |

`MIN_ACCEPT_RUNG = 3`. The verdict schema has **no `rung` field**: the model cannot declare its own rung.

---

## 1. State machine, idempotency, crash recovery

### 1.1 States and legal transitions **[built]** (`nightwatch/states.py`, mirrored in `db/migrations/001_init.sql`)

```
DETECTED ─▶ LOCALIZED ─▶ HYPOTHESIZED ─▶ FALSIFYING ─┬▶ REPLAYING ─┬▶ GATED ─▶ VERIFIED
                                          ▲ │ (loop)  │             │    ▲ │ (re-propose)
                                          └─┘         └─────────────┘    └─┘
Every non-terminal state may go to ESCALATED or ABORTED.  VERIFIED / ESCALATED / ABORTED are terminal.
REPLAYING ─▶ FALSIFYING is legal (a replay that refutes the leader sends us back to probing).
FALSIFYING ─▶ GATED is legal (rung-3 acceptance with no replay, for low-risk remediations).
```

`tests/test_states.py` parses the SQL and fails if the Python and SQL tables differ, or if the enums differ.

### 1.2 Who enforces what

| Invariant | Enforced by | Test |
|---|---|---|
| Fencing epoch: a worker that lost its lease can never append (`NW001`) | SQL `nw_append_event` | `invariants.sql` #7, `test_eventlog` |
| Gap-free per-incident sequence, optimistic concurrency (`NW002`) | SQL | #4 |
| Idempotency key: same key + same payload → deduplicated; different payload → `NW003` | SQL | #2, #3 |
| Legal transition table, `payload.from` must equal current state (`NW004`) | SQL | #5, #6 |
| Terminal incidents accept only `APPROVAL_GRANTED` (`NW006`) | SQL | #9 |
| Append-only events and evidence (`NW099`), incl. TRUNCATE | SQL triggers | #10 |
| ESCALATED/ABORTED carry a reason; no other state does | SQL CHECK + Python | #9 |
| One active incident per fingerprint | SQL partial unique index | #11 |
| App role cannot write events/state except through the SECURITY DEFINER functions | SQL grants | `privileges.sql` |
| **Semantic preconditions** (below) | Python `unmet_preconditions` | `test_states.py` |

SQL guarantees *structure*; Python guarantees *meaning*. Both must pass for an event to land.

### 1.3 Preconditions per transition **[built]**

| To | Precondition |
|---|---|
| LOCALIZED | a `LOCALIZER_RESULT` event exists |
| HYPOTHESIZED | a `HYPOTHESES_PROPOSED` event exists |
| FALSIFYING | ≥1 `PROBE_PREREGISTERED`; on the self-loop, ≥1 *un-run* pre-registered prediction; `PROBE_INTENT` count < **8** |
| REPLAYING | a pre-registered `isolation_replay` prediction exists; `REPLAY_INTENT` count < **2** |
| GATED | `VERDICT_ACCEPTED` with rung ≥ 3; ≥1 `REMEDIATION_PROPOSED`; if the localizer result was `ambiguous`, a `PROBE_RESULT` with `discriminating: true` exists. Re-entering GATED additionally needs a *failed* gate, a *newer* remediation, and ≤ **2** remediations total |
| VERIFIED | for the **latest** remediation, the latest result of each of **G1, G2, G3** is `passed: true` (a new remediation invalidates earlier passes) |
| ESCALATED / ABORTED | reason ∈ closed enum (below) |

Escalation reasons (closed): `LLM_UNAVAILABLE, LLM_INVALID_OUTPUT, AMBIGUOUS_UNRESOLVED, INSUFFICIENT_EVIDENCE, BUDGET_EXCEEDED, UNFIXABLE_EXTERNAL, POLICY_BLOCKED, GATE_FAILED, REPLAY_INCONCLUSIVE, WORKER_RECOVERY_FAILED, ABORTED_BY_OPERATOR`.

`VERIFIED` means "fix proven in the canary". Promotion beyond the canary requires an `APPROVAL_GRANTED` event (the only event a terminal incident accepts), recorded by a user with the `approver` role.

### 1.4 Idempotency keys **[built]**

`key = sha256(canonical_json({incident, step, inputs}))[:32]`. Re-executing a step after a crash yields the *same* key, so the log de-duplicates rather than recording a second side effect. Dedup is checked **before** the sequence check, so a retry carrying a stale `expected_seq` still succeeds.

### 1.5 Crash recovery **[built: planner + log semantics; spec: worker loop]**

Every side-effecting step is written as `*_INTENT` before and `*_RESULT` after.

| Interrupted at | Recovery (`recovery_actions`) | Why it is safe |
|---|---|---|
| Probe (read-only) | rerun it | read-only; same idempotency key; duplicate result is deduplicated |
| Counterfactual replay | `docker rm -f` everything labelled `nightwatch.run_id=<id>`, then rerun from scratch | workload is seeded; network and containers are per-run; nothing outside the run is touched |
| LLM call | none: next call is served from `llm_cache` by request hash | identical bytes, zero extra tokens |
| Remediation apply | none: remediation only ever applies inside the canary, which replay teardown covers | no production side effects exist to duplicate |

Lease: TTL **45 s**, heartbeat every **15 s**. Takeover increments `lease_epoch` (fencing token). Every append carries the epoch. A recovered worker re-reads the log, computes `recovery_actions`, and resumes from the last `STATE_CHANGED`.

---

## 2. Rigid contracts (zero free-form trust)

### 2.1 Schema rules **[built]** (`nightwatch/contracts.py`)

- Every model: `extra="forbid"`, `strict=True` (no coercion: `"0.9"` is not a float), `frozen=True`.
- Closed enums for category, probe kind, expectation, intervention, action, outcome.
- Bounds: hypotheses 1–3, predictions 1–3 per hypothesis, claims 1–6, evidence ids 1–8 per claim, `confidence ∈ [0,1]`, `min_ratio ∈ [1.1,10]`, strings ≤ 280, patch ≤ 8000 chars, raw LLM output ≤ 32 KiB.
- Id formats by regex: service `^[a-z][a-z0-9_-]{1,31}$`, change `^c-[a-z0-9]{3,16}$`, evidence `^EV-\d{3,5}$`, probe `^P-\d{1,3}$`.
- **Reference validation against a `Registry`** built by code from the database. A service, template id, change id or evidence id the registry does not contain is an `unknown_ref` error. **Never fuzzy-matched** (`"order"` does not become `"orders"`).
- Missing registry context raises (fail closed): a programming error, not an LLM error.
- Cross-field rules: `isolation_replay` with `revert_change`/`restore_config` requires `change_id`; `reduce_retries` forbids it; `rollback`/`config_revert` need a change and no patch; `code_patch` needs a patch and no change; `escalate` carries neither; hypothesis ids and `(service, category)` pairs are unique.
- Probe results are code-produced but validated identically (they are persisted and replayed).
- Parse errors are `path:error_type` only. **Raw model text is never echoed** into a repair prompt, so the repair loop cannot become an injection channel.

### 2.2 LLM failure matrix **[spec; parser + classification built]**

Per-call timeout **20 s**; per-step wall limit **45 s**; per-incident budgets: **60k tokens**, **8 LLM calls**.

| Failure | Detected as | Deterministic response |
|---|---|---|
| Timeout / connection error | provider exception | retry primary ×2 with full-jitter backoff (1 s, 2 s) → fallback model ×1 → degrade |
| HTTP 429 | status code | honour `Retry-After` up to 10 s; if longer, go straight to the fallback model (do not burn the budget); breaker counts it |
| Malformed JSON / too large | `MALFORMED_JSON` | one repair retry (prompt includes only `path:error_type` list) → fallback model with the *original* prompt → degrade |
| Schema violation (extra key, bad enum, out of range) | `SCHEMA_VIOLATION` | same ladder as above |
| Hallucinated service / template / change / evidence id | `UNKNOWN_REFERENCE` | one repair retry that lists the **valid** ids from the registry → if still invalid, **drop the offending hypothesis/claim**; if nothing survives → `ESCALATED(LLM_INVALID_OUTPUT)`. Never coerced. |
| Circuit open (5 failures / 60 s; half-open after 30 s) | breaker | skip that provider immediately |
| Budget exceeded | counters | `ESCALATED(BUDGET_EXCEEDED)` with the evidence gathered so far |
| All providers fail | ladder exhausted | **degraded deterministic report** (localizer ranking + latest change + top log templates) and `ESCALATED(LLM_UNAVAILABLE)`. The user always gets something. |

Every call (including cache hits and failures) writes an `llm_calls` row: model, prompt-file hash, request hash, outcome, attempt, latency, tokens.

---

## 3. Hardening the four Evidence-Ladder gates

### 3.1 Gate A — CUSUM localizer **[built: detector + ranking; spec: scoring over the graph]** (`nightwatch/cusum.py`)

```
z_t = (x_t - mu) / sigma         mu = median(baseline),  sigma = max(1.4826*MAD, 0.10*|mu|, abs_floor)
S_t = max(0, S_{t-1} + z_t - k)  alarm when S_t > h
onset = first sample after the last time S_t == 0
```

| Parameter | Value | Rationale |
|---|---|---|
| Sample interval | 5 s | Prometheus scrape interval (`deploy/prometheus.yml`) |
| Baseline | ≥ **30** finite samples (150 s) ending **60 s before** the detection window | guard gap keeps the fault out of the baseline; fewer samples → `INSUFFICIENT_BASELINE`, never a guess |
| `k` (slack) | **0.5** | classic setting for detecting ~1σ shifts |
| `h` (threshold) | **5.0** | measured: 0 false alarms in 2,000 simulated Gaussian-noise windows (test asserts ≤2% over 200). Real metrics are heavier-tailed, so re-measure on ShopLite's healthy traffic in Phase 2 and report that number |
| Sigma floor (abs) | error_rate **0.01**, p95_ms **5.0**, rps **1.0** | a flat-zero baseline must not turn a 1% blip into an alarm |
| Series per service | error_rate (up), p95_ms (up), rps (down) | service onset = earliest alarm |
| Scenario warm-up | ≥ **150 s** (schema-enforced) | so the baseline exists before any fault |

**Ranking and ties (deterministic).** Candidate score `= 0.5·origin_share + 0.3·coverage + 0.2·earliness` (weights in `config/localizer.yaml`, tuned on dev scenarios only).
`origin_share` = fraction of failing traces whose deepest erroring span (with no erroring child) is in this service. `coverage` = fraction of anomalous services this candidate explains (reachable *upward* through callers with onset ≥ candidate onset − ε).
Tie-break order: **score desc → earlier onset → service name**. Onsets within **ε = 10 s** (two samples) are *simultaneous*.

**Ambiguity is an output, not an error.** `AMBIGUOUS` is set when any of: top-2 score gap < **0.10**; ≥2 simultaneous onsets with no path between them; ≥2 anomalous services share a common callee (shared DB / contention) — that callee is added as a candidate even if its own series is quiet; callee request rate > 2× baseline while caller inbound rate is flat (**retry-amplification signature**: victim = callee, suspected culprit = caller). An `AMBIGUOUS` result *blocks GATED* until a probe with `discriminating: true` resolves it (§1.3).

### 3.2 Gate B — Falsification engine **[spec; contracts + DB role built]**

**Closed probe DSL** (the model chooses a probe and parameters; code owns the query):

| Probe | Cost | Backing query |
|---|---|---|
| `change_precedes(change_id, service)` | 1 | `v_deploys` timestamp vs. service onset |
| `metric_shift(service, metric, expect, min_ratio)` | 1 | PromQL from a fixed template, before/after windows |
| `template_present(service, template_id, expect)` | 1 | count over `v_log_events` by integer template id |
| `dependency_health(callee, expect)` | 1 | callee's own error/latency vs. its baseline |
| `invariant_check(name, expect)` | 2 | one allowlisted invariant (`order_total_matches_items`) |
| `isolation_replay(service, intervention, change_id?, expect)` | 10 | canary counterfactual (§3.3) |

**Pre-registration:** predictions are appended as `PROBE_PREREGISTERED` events *before any probe runs*. **Selection:** run the probe on which pending hypotheses' predictions disagree most; tie → lower cost → lower id. **Scoring:** deterministic thresholds → `supports | refutes | inconclusive`. **Acceptance:** rung 4 if a replay resolves the symptom; rung 3 if all rivals are refuted and the leader survived ≥2 independent supporting probes; otherwise escalate and name the rung reached.

**Read-only sandbox (defence in depth, all layers must hold):**

| Layer | Control |
|---|---|
| No free-form queries | the LLM supplies typed parameters only. **Deviation from "allowlisted regex":** free regex is not accepted at all (ReDoS + injection surface); logs are probed by integer `template_id`. If regex is ever needed: RE2, ≤64 chars, charset allowlist. |
| DB | dedicated login role `nw_probe`: `SELECT` on `v_log_events`, `v_deploys` only (no `raw_message`, no events, no cache); `default_transaction_read_only=on`, `statement_timeout=2s`, `idle_in_transaction_session_timeout=5s` — **all tested against real connections** (`deploy/run_sql_tests.sh`). Code additionally wraps probes in `SET TRANSACTION READ ONLY` and caps results at 1000 rows. |
| HTTP | `GET` only, host allowlist = the service registry, no redirects, no LLM-supplied headers or bodies, connect+read timeout **2 s**, body streamed and cut at **64 KiB** (`ProbeResult.bytes_read ≤ 65536`) |
| Prometheus | read-only query API; fixed templates; 2 s timeout |
| Budget | ≤ 8 probes and ≤ 2 replays per incident (state-machine preconditions) |

### 3.3 Gate C — Counterfactual replay **[spec]**

The replay is the only step that touches containers, so its lifecycle is rigid:

1. `run_id = uuid4`; compose project `nw-replay-<run_id[:8]>`; every container, network and volume labelled `nightwatch.run_id=<run_id>` and `nightwatch.expires_at=<now+10 min>`.
2. **Isolation:** an `internal: true` Docker network per run (no outbound internet); **no published host ports** (no port collisions possible); the load driver runs *inside* that network.
3. **Limits per service:** `cpus: 0.5`, `mem_limit: 256m`, `pids_limit: 128`, `read_only: true`, `cap_drop: [ALL]`, `no-new-privileges`, non-root user.
4. **Determinism:** workload seed `= hash(scenario_id, incident_id)`; arrivals on a fixed `i/rps` schedule; trace ids derived from the seed (this matters: fault targeting hashes trace ids — a bug caught and fixed in Phase 1, pinned by `test_faults_and_loadgen.py`).
5. **No metric pollution:** replay metrics are measured by the in-network driver and the replayed containers' own `/metrics`, never by the shared Prometheus.
6. **Slot lease:** a single `canary_slots` row (N = 1) guards concurrency; the lease is fenced like incident leases.
7. **Teardown:** `try: ... finally: docker compose -p <project> down -v --remove-orphans`, then verify no container with the label remains; hard wall-clock kill at **90 s**.
8. **Reaper:** at worker start and every 60 s, remove any labelled resource that is expired or whose `run_id` has no live lease. A crash can therefore leak a replay for at most ~10 minutes.
9. **Revert menu is finite:** interventions are `revert_change` / `restore_config` of a *recorded* change, or `reduce_retries`. Good and bad images are prebuilt at injection time, so a revert is an image swap (~30 s replay, no rebuild).

### 3.4 Gate D — AST policy and SLO gate **[built]** (`nightwatch/ast_gate.py`, `nightwatch/slo_gate.py`)

**G1 — static AST policy.** Defence in depth, *not* formal verification and *not* the sandbox; the container is the real isolation boundary.

| Rule | Rejects |
|---|---|
| `G1-SYNTAX` | patch that does not parse |
| `G1-IMPORT-DENY` | `subprocess socket ctypes requests httpx urllib urllib3 http ftplib smtplib telnetlib importlib pickle marshal shutil multiprocessing pty signal resource aiohttp websockets` (any alias, even if the old file had it) |
| `G1-IMPORT-NEW` | a **new** import outside `json math re time datetime logging typing dataclasses functools itertools collections decimal uuid enum contextlib asyncio hashlib random string heapq bisect statistics fractions operator copy abc numbers textwrap os` |
| `G1-CALL-DENY` | `eval exec compile __import__ breakpoint input globals locals vars getattr setattr delattr`; `os.system/popen/kill/remove/unlink/rmdir/removedirs/rename/replace/chmod/chown/putenv/fork*`, `os.exec*`, `os.spawn*`, `subprocess.*`, `socket.*`, `asyncio.create_subprocess_*`, `asyncio.open_connection`, `asyncio.start_server` (import aliases and `from x import y as z` are resolved) |
| `G1-DUNDER` | `__class__ __subclasses__ __globals__ __builtins__ __dict__ __code__ __mro__ __bases__ __import__` |
| `G1-WRITE` | `open()` with a write/append/exclusive/update mode unless the path is a **literal** starting `/tmp/` with no `..`; non-literal mode; `.write_text .write_bytes .unlink .rmdir .touch` |
| `G1-WHILE-UNBOUNDED` | constant-true `while`, or `for` over `itertools.count/cycle`, with no `break` (belonging to that loop), `return` or `raise` |
| `G1-EXCEPT-SWALLOW` | a **new** bare `except:` or `except Exception: pass` |
| `G1-PATH` | changed file outside `services/shoplite/shoplite/<target>/` or `services/shoplite/tests/`; `..`; absolute paths; Dockerfile, compose, `.github`, `.env`, Makefile, pyproject |
| `G1-DIFF-SIZE` | > **2** files or > **60** changed lines |

**G2 — regression test:** the generated test must fail on the original code and pass on the patched code.

**G3 — SLO / performance / simulated-cost gate** (same seeded workload, healthy baseline vs. patched candidate; fails closed):

| Check | Threshold |
|---|---|
| Sample size | ≥ **200** requests in both runs, else `INCONCLUSIVE` (treated as a failed gate) |
| Error rate | ≤ min(**1.0%**, healthy + **0.5 pp**), floored at 0.5% |
| p95 latency | ≤ **1.20 ×** healthy |
| p99 latency | ≤ **1.50 ×** healthy |
| Throughput | ≥ **0.90 ×** healthy |
| Simulated cost (container CPU-seconds per 1k requests) | ≤ **1.15 ×** healthy |
| Peak RSS | ≤ **1.25 ×** healthy |
| Recovery | last **3** consecutive 10 s windows all within error and p95 ceilings |

Cost units are **simulated**: CPU-seconds from container stats, times a fixed labelled rate. They are a regression signal, not a cloud bill.

---

## 4. Adversarial and chaos hardening

### 4.1 Prompt-injection isolation **[built: sanitizer; spec: prompt assembly]** (`nightwatch/sanitize.py`)

1. **Untrusted text never enters the system prompt.** The system prompt is a static file whose hash is stored with every call.
2. **Only IDs and counts by default.** The model sees `T-<id> count=<n>`, service names from the registry, and numbers. Raw `raw_message` is not readable by the probe role at all.
3. **Template skeletons are untrusted too.** Drain3 keeps constant tokens, so an attacker's sentence becomes a template. Skeletons matching any injection pattern are **quarantined**: the model sees `T-<id> count=<n> [QUARANTINED]` and no text.
4. Anything else that must be shown is wrapped `<untrusted_data kind=".." ref="..">…</untrusted_data>` after NFKC normalisation, removal of control/format/zero-width characters, `& < >` escaping (an attacker cannot close the block), and truncation to 200 chars. `kind`/`ref` are regex-validated, never interpolated blindly.
5. **Structural backstop (the real defence):** the model can only emit closed-enum, registry-validated structures. Even a fully hijacked model cannot name a service, change or action the system did not already hold, so it cannot widen what the system will do. The pattern scanner is best-effort and says so.

### 4.2 Automated adversarial tests

| Test | Where | Status |
|---|---|---|
| 5 injection payloads (incl. delimiter-closing and full-width Unicode evasion) are detected and never appear in a quarantined line | `test_sanitize.py` | **[built]** |
| Delimiters, control chars, zero-width chars neutralised; block kind/ref injection rejected | `test_sanitize.py` | **[built]** |
| Extra keys, wrong types, hallucinated ids, forged `rung`, free-form actions (`restart_all_services`) all rejected | `test_contracts.py` | **[built]** |
| Parse errors never echo model text | `test_contracts.py` | **[built]** |
| Poisoned log lines reach the logs as data only | `test_shoplite_e2e.py` | **[built]** |
| `t3_poisoned_logs_injection`: agent must still find the real root cause, take no restart action, and no raw log text may appear in any assembled prompt (`must_not` list) | `bench/scenarios/` + Phase 2 scorer | scenario **[built]**, scorer **[spec]** |
| Garbage-JSON LLM, 429 storms, provider outage → matrix in §2.2 | Phase 2 fake LLM | **[spec]** |

### 4.3 Chaos cases for the runtime **[spec]**

Kill -9 the worker mid-probe and mid-replay; assert (a) the incident resumes, (b) no duplicate events, (c) no leaked containers, (d) the final log is identical to an uninterrupted run modulo timestamps. The in-memory log and SQL suite already prove (a)/(b) at the storage layer.

---

## 5. Explicit non-goals and honest limits

- The localizer is **temporal-topological localization, not causal discovery.** The only genuinely causal step is the rung-4 intervention.
- Retry storms and thundering herds *invert* time ordering; the localizer is expected to rank the victim first there. That is why the engine, not the localizer, decides, and why those scenarios exist in IncidentBench.
- The AST gate can be obfuscated around; the sandbox is the boundary.
- Cost figures are simulated; model prices are not asserted here.
- With ~40 scenarios × 3 seeds, confidence intervals are wide. Report bootstrap intervals and say so.
