# Architecture (one page)

Everything here is read off `db/migrations/010-027`, `nightwatch/`, `incidentbench/` and `docker-compose.master.yml`. Where a part is a stand-in, it says so.

## Components

| Component | Path | What it does |
|---|---|---|
| ShopLite shop | `services/shoplite/shoplite/` (`shop.py`, `store.py`, `catalog.py`) | The system under test: a checkout service over PostgreSQL (`shop.*` functions). Releases (`healthy`, `v2`, `v1r`, `v2fix`, `v1ok`, ...) are pricing/defect variants in `catalog.py`. With `SPANS=1` it writes request spans to `obs.span` |
| Detector and agent loop | `nightwatch/cusum.py`, `nightwatch/agent/loop.py` | CUSUM change detection on the live error rate, then localize, hypothesize, register predictions, probe, assess, rank, pick a candidate. Every step is an append-only event guarded by the incident's lease epoch |
| Probes and reasoning | `nightwatch/agent/probes.py`, `reasoning.py` | 4 fixed read-only probes; deterministic validation of model output and deterministic assessment and ranking |
| Model providers | `nightwatch/agent/provider.py` | Scripted `FakeProvider`, plus Anthropic and OpenAI-compatible (OpenAI, Gemini, Grok) over the standard library. The model proposes; it never decides |
| Sanitizer | `nightwatch/sanitize.py` | Untrusted telemetry text is quarantined or escaped before it reaches a prompt |
| Replay verifier | `nightwatch/replay/` (`engine.py`, `driver.py`, `workload.py`, `targets.py`), `nightwatch/verifier.py`, `ledger.py`, `oracle.py` | Replays one frozen workload against arms B (broken), C (control) and F (candidate), seals each run, audits the ledger with an independent price oracle, writes manifests, and calls `ctl.decide` |
| Executor | `nightwatch/executor.py` | After `VERIFIED_REPLAY`: applies an approved action with policy, compare-and-swap, post-apply health check, rollback or quarantine, and `reconcile()`. The runtime is `InMemoryRuntime` (simulated) |
| Console | `nightwatch/console.py`, `nightwatch/console_static/` | Localhost HTTP + Server-Sent-Events read surface and operator buttons (approve, revoke, resolve, execute). No logic of its own beyond token and request checks |
| Postmortem | `nightwatch/postmortem.py` | Markdown report built from the incident's rows, including a SQL re-hash of the event chain |
| IncidentBench | `incidentbench/` | 16 headline cases plus extension case H3, three systems S1 (runbook), S2 (free model loop), S3 (NightWatch), and the runners (`compose_main`, `live_main`, `stability_main`, `false_accept_main`, `operating_main`) |
| Database | `db/migrations/`, `docker-compose.master.yml` | One PostgreSQL 16 container; migrations 010-027 are mounted into `docker-entrypoint-initdb.d`, then `deploy/90_master_roles.sh` gives the roles a login |

## Schemas (`010_master_ctl.sql`)

- **`ctl`**: control plane. `incident` (phase, lease owner, epoch, seq), `event` (append-only, hash-chained), `dispatch` (model/probe call slots), `hypothesis`, `prediction`, `observation`, `assessment`, `release` (eligible candidates), `target` (what is running: image, config, generation, state), `experiment`, `arm`, `manifest`, `receipt` (the verdict and its digest), `protocol`, `principal_scope`, `session`, `command` (idempotency), `action` (operator approval and execution state).
- **`shop`**: the shop's own books: `run_guard` (open/sealed run), `intent`, `shop_order`, `charge`.
- **`eval`**: replay bookkeeping: `offer`, `attempt`, `assignment`.
- **`obs`**: telemetry: `span`, and `deploy` (added in `023_agent.sql`).

Application roles have no direct write privilege on these tables. Every transition is a `SECURITY DEFINER` function (`020`, `022`, `023`, `025`), and a trigger makes the verdict-bearing tables append-only.

## Roles and what each can call

| Role | Can execute | Can read |
|---|---|---|
| `nw_agent` | `ctl.open_incident`, `claim`, `append_event`, `advance`, `reserve_dispatch`, `settle_dispatch`, `register_hypothesis`, `register_prediction`, `record_observation`, `decide`, `register_protocol`, `plan_experiment`, `assess`, `open_child` | `ctl.release`, `ctl.target` |
| `nw_runner` | `shop.open_run`, `shop.seal_run`, `ctl.write_manifest`, `ctl.arm_transition`, `obs.record_deploy` | `shop.*` ledger tables, `eval.offer/attempt` (and insert into them), `ctl.manifest/arm/experiment`; inserts `obs.span` |
| `nw_shop` | `shop.begin_checkout`, `commit_checkout`, `reject_checkout`, `get_checkout`, `obs.record_spans` | `shop.intent` |
| `nw_reader` | nothing | the `ctl` surface (incident, event, dispatch, hypothesis, prediction, observation, assessment, experiment, arm, manifest, receipt, protocol, release, target, action), not `ctl.session` |
| `nw_probe2` | nothing | `obs.span`, `obs.deploy` only; read-only transactions, 2 s statement timeout |
| `nw_operator` | `ctl.approve_action`, `revoke_action`, `resolve_quarantine` | `ctl.incident`, `receipt`, `experiment`, `target`, `action` |
| `nw_executor` | `ctl.start_action`, `finish_action` | `ctl.receipt`, `experiment`, `target`, `action` |

No role can do two of: verify (`nw_agent`), approve (`nw_operator`), apply (`nw_executor`). In the demo deployment all roles share one password (`deploy/90_master_roles.sh`), so this is privilege separation, not credential separation (see `docs/THREAT_MODEL.md`).

## Flow: detection to apply

```mermaid
flowchart TD
    Shop["ShopLite shop (nw_shop)"] -->|"obs.record_spans"| Span[("obs.span")]
    Span -->|"nw_probe2 read-only"| Det["CUSUM detector"]
    Det -->|"ctl.open_incident + ctl.claim (lease, epoch)"| Inc[("ctl.incident / ctl.event")]
    Inc --> Hyp["Model proposes hypotheses + predictions"]
    Hyp --> Val["Deterministic validator (sanitized input)"]
    Val -->|"register_hypothesis / register_prediction"| Reg[("registered BEFORE any observation")]
    Reg --> Prb["4 probes, dispatch slot reserved first"]
    Prb -->|"record_observation (needs a prior prediction)"| Obs[("ctl.observation")]
    Obs --> Rank["ctl.assess + rank: one survivor, 2+ independent lineages"]
    Rank -->|"no unique supported cause"| Esc["ESCALATED to a human"]
    Rank -->|"bad_deploy"| Cand["Model picks a candidate from ctl.release eligible set"]
    Cand --> Plan["ctl.plan_experiment"]
    Plan --> Rep["Replay arms B, C, F (nw_runner), seal run, ledger audit, 12 manifests"]
    Rep -->|"ctl.decide"| Rec[("ctl.receipt: digest, TTL 1 h")]
    Rec -->|"REFUSED / INCONCLUSIVE"| Child["ctl.open_child: exclude candidate, try next"]
    Child --> Hyp
    Rec -->|"VERIFIED_REPLAY"| Appr["Operator: ctl.approve_action(receipt digest)"]
    Appr --> Act[("ctl.action AUTHORIZED, expires with the approval TTL")]
    Act --> Exec["Executor: policy, ctl.start_action, runtime.deploy"]
    Exec --> Hc["Health check"]
    Hc -->|"healthy"| App["ctl.finish_action APPLIED: target moves by compare-and-swap on generation"]
    Hc -->|"unhealthy"| Rev["Roll back; REVERTED, or QUARANTINED if the rollback cannot be proven"]
```

## Flow: approval and apply (what the database checks)

```mermaid
sequenceDiagram
    participant Op as Operator (console, nw_operator)
    participant DB as PostgreSQL (ctl functions)
    participant Ex as Executor (nw_executor)
    participant Rt as Runtime (InMemoryRuntime, simulated)
    Op->>DB: approve_action(op, scope, key, incident, receipt, digest, ttl)
    DB-->>Op: AUTHORIZED, or refusal: wrong digest, not VERIFIED_REPLAY, expired, stale target, not an operator
    Ex->>DB: start_action(action, max_per_hour)
    DB-->>Ex: release to deploy and previous release, or EXPIRED / INVALIDATED / rate limit
    Ex->>Rt: deploy(candidate)
    Ex->>Ex: health check
    alt healthy
        Ex->>DB: finish_action(APPLIED)
        DB->>DB: target image, config, generation+1 (only if generation unchanged)
    else unhealthy or deploy error
        Ex->>Rt: deploy(previous), then verify current() equals previous
        Ex->>DB: finish_action(REVERTED or QUARANTINED)
    end
```

## What is a stand-in

- **Runtime:** `InMemoryRuntime`; no orchestrator adapter exists. `--demo-executor` also uses an always-healthy health check. `CanaryHealth` (a small replay plus ledger audit) is available to the executor but is not what the console demo wires in.
- **Telemetry in the benchmark** is generated by SQL; the live demo uses the real shop's spans with a staged defect.
- **Replay payment provider** is an in-process stub with fixed latency (the verifier's evidence says `not_modelled`).
- **Frontend decision-card page** (`frontend/`) is a static page built from a recorded run, separate from the console.
