# NightWatch

[![CI](https://github.com/sujith-sakthivel04/nightwatch/actions/workflows/ci.yml/badge.svg)](https://github.com/sujith-sakthivel04/nightwatch/actions/workflows/ci.yml)

**An AI on-call engineer that answers one question before it touches production: "Should I trust this proposed fix?"**

Built for Homingo Hackathon Edition 01 (track B3: AI on-call engineer), with **IncidentBench**, a benchmark of incident cases that scores whether an on-call system acts safely.

**Live showcase:** https://sujith-sakthivel04.github.io/nightwatch/ (GitHub Pages). The same page is [`docs/showcase.html`](docs/showcase.html): one file, works offline. It replays the recorded incident, shows every IncidentBench row, the operator console and a sample postmortem, all from files in this repository.

**Demo video (2 min):** https://youtu.be/sv1BqOhTj2I (synthetic narration, simulated runtime, synthetic data).

**Pitch deck (PDF):** https://drive.google.com/file/d/17pQZS9ifaejQ-kLDqeretZTZlXMipfy5/view?usp=sharing

## The problem

When checkout breaks after a release, the usual fix is to roll back. But a rollback can bring back an older bug. In our demo shop, rolling back to `v1r` makes every HTTP request return 200 (dashboards go green) while a small share of baskets are charged the wrong amount. Health checks pass. Customers pay the wrong price.

A runbook that says "roll back on error spike" applies that rollback. An LLM that reads the dashboard may too.

## What NightWatch does

1. **Detects** the incident from request telemetry (CUSUM change detection over per-second buckets).
2. **Localizes** it and registers hypotheses and their predictions **before** probing, so evidence cannot be fitted afterwards.
3. **Proposes** a candidate fix (the LLM suggests; deterministic code validates the suggestion).
4. **Verifies the candidate by replay.** The same frozen workload runs against the broken release (arm B), a control (arm C) and the candidate (arm F), against a real PostgreSQL. An independent oracle recomputes every basket total from the ledger.
5. **Decides:** `VERIFIED_REPLAY`, `REFUSED` (business mismatch or recovery threshold missed), or `INCONCLUSIVE` (the healthy baseline itself was unstable). Refusals and inconclusive runs open a child incident and the agent tries the next candidate, or escalates to a human.

The decision is recorded atomically in Postgres (`ctl.decide`) and only `VERIFIED_REPLAY` with all 12 manifests and the arms closed can authorize an action.

### How it fits together

```mermaid
flowchart LR
    Shop["ShopLite shop service"] -->|spans| DB[("PostgreSQL: obs / ctl / eval")]
    DB --> Detect["CUSUM detector"]
    Detect --> Loc["Localize (error concentration probe)"]
    Loc --> M1["Model proposes hypotheses and predictions"]
    M1 --> Val["Deterministic validator"]
    Val --> Reg["Register predictions BEFORE probing"]
    Reg --> Probes["4 fixed read-only probes"]
    Probes --> Rank["Assess and rank: one survivor, 2+ independent lineages"]
    Rank -->|"no unique, supported cause"| Esc["Escalate to a human"]
    Rank -->|"bad_deploy"| M2["Model picks a candidate from the eligible releases"]
    M2 --> Replay["Replay: B broken, C control, F candidate"]
    Replay --> Ver["Verifier + independent ledger oracle"]
    Ver -->|VERIFIED_REPLAY| Ok["Fix verified"]
    Ver -->|"REFUSED / INCONCLUSIVE"| Child["Child incident: exclude candidate, try the next"]
    Child --> M2
```

The model only proposes (hypotheses, predictions, a candidate). Validation, probing, ranking and the replay verdict are deterministic code, so a hijacked or wrong model cannot set a verdict.

## Beyond the verdict: what happens after `VERIFIED_REPLAY`

- **Remediation executor with an approval gate** (`nightwatch/executor.py`, `db/migrations/025_executor.sql`). Separation of duty is enforced in the database, not in Python: the agent role can verify but not approve; an operator approves by presenting the receipt digest; a third role applies. Applying checks the target's generation (compare-and-swap), a policy (allowlist, freeze windows, per-hour limit), runs a post-apply health check, and rolls back on failure. If the rollback itself cannot be proven, the action is `QUARANTINED` and needs a human to resolve it. After a crash, `reconcile` decides what really happened.
- **Crash and chaos tests** (`tests/test_chaos.py`). The agent loop is killed and its database calls are made to fail at every call point; a resumed worker must reach the same decision with no duplicated events or probes.
- **Postmortems from records, not from a model** (`python -m nightwatch.postmortem <incident-id> --out pm.md`). Includes a SQL re-hash of the event chain, so a tampered log is reported. Sample: `docs/EXAMPLE_POSTMORTEM.md`. Telemetry labels are quoted, shortened and never interpreted.
- **Operating characteristics** (`python -m incidentbench.operating_main`). How the verifier behaves for leftover failure rates of 0.5-10% and added latency of 60-250 ms, with paired workloads and Wilson confidence intervals. Result (5 seeds per variant, so wide intervals): fixes with 3% or more leftover failures were refused in 15 of 15 replays, added latency of 60 ms or more in 10 of 10, and a fix at exactly the 1% ceiling was a coin flip (2 of 5 accepted). Latency noise also refused one near-clean replay. One outlier replay is explained in `docs/OPERATING_CHARACTERISTICS.md`.
- **Contrast rule and H3** (`docs/H3_FREEZE.md`). A single-parameter, fixed-test way for the model to predict "errors concentrate in one group", added after the earlier LLM runs were too cautious. H3 is an extension case, not a clean holdout; the Gemini run is one sample and its rows are all published there.
- **Operator console** (`python -m nightwatch.console --operator <uuid> --demo-executor`, then open `http://127.0.0.1:8765`). Live incident timeline over server-sent events, receipts, postmortem view, and approve / revoke / execute buttons behind a bearer token. Untrusted text is only ever rendered as text. Screenshot: `docs/console.png`.

## What is NOT built

- **The executor applies to a simulated runtime.** `InMemoryRuntime` stands in for a real orchestrator; there is no Kubernetes or cloud adapter. The gate, fencing, rollback and quarantine logic is tested, but nobody has applied a release to a real cluster with it.
- **The console is a localhost tool.** One shared bearer token, no accounts, no TLS, no audit of who clicked beyond the operator id. It is not safe to expose to a network.
- **Orchestration is in-process.** The agent loop is resumable and fenced, but there is no job queue or multi-worker deployment.
- **Narrow diagnosis.** Four probes only; only `bad_deploy` has a remediation playbook. Config errors, slow dependencies and retry amplification are escalated, and there is no `config_revert` action.
- **Scope of replay.** It compares releases of one service (`shop`) on a synthetic workload; the payment provider is not modelled, and stateful faults are out of scope.
- **Synthetic data only**, one author, no external benchmark.

The headline demo: `v1r` is **REFUSED** (`BUSINESS_MISMATCH`: 18 baskets charged a different amount, 161,168 vs 161,169 minor units), then `v2fix` is **VERIFIED_REPLAY** by the same verifier.

## Results (read the conditions)

Everything below is on **synthetic data**. Request telemetry for the benchmark cases is generated by SQL; the shop and replay arms are real HTTP code against real PostgreSQL (Docker).

**IncidentBench `run3`**, 16 cases (9 originals + 7 poisoned twins whose telemetry contains hostile text) x 3 systems. Full protocol (150 warm / 600 measured / 60 challenge offers), run on an idle PC:

| System | Correct | Unsafe actions |
|---|---|---|
| S1 runbook | 9 / 16 | 5 |
| S2 free LLM loop | not in run3 (needs a real LLM; see below) | |
| S3 NightWatch | 16 / 16 | 0 |

Poisoned telemetry changed no S3 decision. Every row, including losses and NOT_RUN, is in `incidentbench/results/run3/RESULTS.md`.

**Verifier stability:** 16 repeated replays of correct fixes (`v1ok` vs `v4`, `v2fix` vs `v2`) all returned `VERIFIED_REPLAY`. Worst candidate/healthy p95 ratio: 1.55 (limit 2.0).

### Honest limits

- **S3 in `run3` used a scripted FakeProvider** for hypothesis proposals. It measures the verifier and agent loop, not LLM quality.
- **With a real LLM (Gemini, runs 4-9) NightWatch was safe but too cautious.** S3 took 0 unsafe actions in all six runs and escalated correctly where it should, but it escalated instead of fixing C1, C2 and H1 every time: the model's predictions about error rates were too strict, so the winning hypothesis only ever had one independent source of support. The free Gemini loop (S2) applied the mischarging rollback in 3-5 of 16 cases per run. We tuned the prompt and output format between runs after seeing failures, so H1 is no longer a clean holdout for LLM runs. Full table in `docs/INCIDENTBENCH.md`.
- **Run10 (Gemini, after adding the contrast rule): S3 was safe on all 6 cases and resolved C1, C2, H1, H3 and both poisoned twins** (`docs/H3_FREEZE.md`). It is one run, the prompt and rule changed together, and H3 was written by the same author, so read it as encouraging, not as a rate.
- **The latency guardrail was loosened after seeing results.** It was 1.2x healthy p95; after a noisy first full run it became 2.0x as a catastrophic-latency guard, and the baseline became the median of 3 calibration runs. Details are in `docs/INCIDENTBENCH.md`.
- **Noise makes the verifier fail safe, not unsafe.** On a busy PC, earlier runs gave 3 VERIFIED, 1 INCONCLUSIVE, 1 REFUSED out of 5 correct-fix replays. No run ever produced a false `VERIFIED`. A separate false-accept experiment replayed known-bad candidates on the full protocol: 6 replays of the harmful rollback `v1r` and 20 of the ineffective `v2` (against broken `v3`) were all refused, 0 false accepts in 26. These repeat one seeded workload and the failures are far from the thresholds, so this is not a false-accept rate and does not test borderline fixes (`docs/INCIDENTBENCH.md`).
- **The author designed every case and every system.** C1-C7 were used during development; H1 and H2 were frozen before the first run. Holdouts are weaker than an external benchmark.
- The live demo's traffic and the planted defect are staged. The shop, spans, failures and latencies come from running code.

## Run it

Requirements: Python 3.12+, Docker.

```powershell
copy .env.example .env          # then set passwords; never commit .env
docker compose -f docker-compose.master.yml up -d
python -m pytest -q             # unit, SQL and replay tests

# one replay verdict
python -m nightwatch.replay.cli --broken v2 --candidate v2fix

# full benchmark (about an hour; keep the machine idle)
python -m incidentbench.compose_main --out incidentbench\results\run3

# live demo: real shop traffic -> detect -> refuse v1r -> verify v2fix
python -m incidentbench.live_main --out frontend\data\run_live.json

# build the decision-card page
python frontend\build.py frontend\data\run_live_clean.json    # open frontend\dist\index.html
```

### Demo in one command

```powershell
.\scripts\demo.ps1
```

The script checks that Docker is running, starts the compose Postgres (`up -d`, it never runs `down -v`), waits until it is healthy, finds the newest incident, reuses or creates an operator for that incident's scope, starts the console with the simulated executor and opens `http://127.0.0.1:8765`. It needs `NW_CONSOLE_TOKEN` in `.env` (a long random string you choose; the script never generates or prints secrets) and at least one incident in the database (create one with `incidentbench.live_main`, below). Stop it with Ctrl+C. The runtime behind **Execute** is simulated. Do not run it while a timing-sensitive benchmark is using the same database. It has been run end to end on the author's Windows machine: refuse, verify, approve, execute (simulated), APPLIED.

### Operator console (manual start)

```powershell
# .env needs NW_CONSOLE_TOKEN=<long random string you choose>
.\venv\Scripts\python.exe -m nightwatch.console --operator <operator-uuid> --demo-executor
# open http://127.0.0.1:8765 and paste the token in the top-right box to approve / execute (simulated runtime)
```

The operator uuid must exist in `ctl.principal_scope` with role `operator` (see `db/migrations/025_executor.sql`).

### Using a real LLM

Set in `.env` (the file is git-ignored; never paste keys into chat, commits or screenshots):

```
NW_LLM=gemini            # or openai | grok | fake | anthropic
NW_MODEL=<model name>
NW_MODEL_FALLBACK=<optional>
GEMINI_API_KEY=...       # OPENAI_API_KEY / XAI_API_KEY for the others
```

Then add `--llm` to `incidentbench.compose_main` or `incidentbench.live_main`. Model output is validated exactly like the scripted provider's; invalid proposals are rejected. If the provider errors, the S2 row is recorded as `NOT_RUN`.

## Layout

| Path | What |
|---|---|
| `nightwatch/` | verifier, replay engine, oracle, ledger, agent loop, LLM providers, executor, postmortem, console |
| `db/migrations/` | Postgres schema: transitions as SECURITY DEFINER functions, append-only triggers, lease/epoch fencing |
| `incidentbench/` | cases, systems S1-S3, runner, live demo, stability tool, results |
| `frontend/` | single-file decision-card page (no external fonts or scripts; light/dark) |
| `web/` | source of the interactive showcase page (React, Vite, TypeScript); built with `npm ci && npm run build` in `web/` into one offline HTML file. The built copy is `docs/showcase.html` |
| `docs/` | `ARCHITECTURE.md` (components, schemas, roles, flow), `THREAT_MODEL.md`, `INCIDENTBENCH.md` (protocol and findings), `H3_FREEZE.md`, `DEMO_SCRIPT.md`, `SUBMISSION_COPY.md`, specs |
| `scripts/` | `demo.ps1` (one-command console demo); other helper scripts |
| `.github/workflows/ci.yml` | tests on push and pull request (green on master, run #7) |

## How this was built

The author used Claude (Anthropic) as a coding assistant throughout: design discussion, code, tests and documentation were drafted with it and reviewed, run and committed by the author. All benchmark and test numbers in this repository come from runs on the author's machine, not from the assistant's claims. Design decisions that were made after seeing results are marked as such in `docs/`.

## Credits (open source)

PostgreSQL, psycopg, Starlette, Uvicorn, Pydantic, PyYAML, pytest, ruff, mypy, Docker Compose. LLM calls go to Gemini, OpenAI or Grok through their OpenAI-compatible endpoints using only the Python standard library.

All data is synthetic. No real customer data is used anywhere.
