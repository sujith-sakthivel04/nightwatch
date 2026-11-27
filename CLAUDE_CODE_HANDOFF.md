# Handoff to Claude Code (verification role)

Division of work: the code in this repo is written in a Claude.ai session; **you (Claude Code) run it, report, and fix environment-level failures**.
Do not weaken a test to make it pass. If a test fails because of a real logic defect, report the failing assertion verbatim and stop; do not "fix" it by editing the test.

## Run, in this order, from the repo root (Windows: use the venv python)
1. `.\venv\Scripts\python -m pytest -q`            -> expect all pass (SQL/E2E tests may skip without Postgres; that is fine)
2. `make test-master-sql-docker`                     -> expect `MASTER SQL TESTS: ALL PASSED` and `SEAL RACE: PASSED`
3. `copy .env.example .env` then `make up`           -> expect all containers healthy; paste `docker compose ps` and any error lines
4. `make test`                                       -> paste the summary line

## Report back (paste into the Claude.ai chat)
- Exact pass/fail counts per command; for any failure the first 40 lines of output.
- Do not summarise failures; paste them.

## Status of the build (see docs/MASTER_SPEC_chatgpt_rounds1-3.md for the target)
- DONE: replay verifier (nightwatch/verifier.py), ledger join (nightwatch/ledger.py), master schema (db/migrations/010), sanctioned write paths + roles + immutability (db/migrations/020), SQL tests with mutation checks.
- LEGACY (Phase 1, to be ported, still passing): db/migrations/001_init.sql, nightwatch/{states,eventlog,contracts,slo_gate}.py, services/shoplite.
- DONE (step 2): persistent checkout service services/shoplite/shoplite/{shop,store,catalog}.py on shop.* functions (db/migrations/021), independent price oracle nightwatch/oracle.py, tests/test_shop.py (10 tests; 5 need a PostgreSQL server install and will SKIP on Windows -- run them in Docker: `docker run --rm -v "${PWD}:/repo" -w /repo python:3.12 ...` is NOT needed; instead run `make test-master-sql-docker` for SQL and rely on the 5 pure tests locally).
- NOT YET VERIFIED ANYWHERE BUT THE AUTHOR'S SANDBOX: `PgStore` (psycopg 3) in store.py. Sandbox had no driver, so tests use a psql-backed stand-in. Please smoke-test it: start the compose Postgres with migrations 010,020,021 applied, set DATABASE_URL for role nw_shop, run `uvicorn shoplite.shop:create_app --factory` with RELEASE=healthy RUN_ID=<uuid> after `SELECT shop.open_run('<uuid>')` as nw_runner, POST one /checkout and report the result.
- DONE (step 3): replay engine nightwatch/replay/{engine,driver,workload,targets,sqlio,cli,ids}.py, migration db/migrations/022_replay.sql, docker-compose.master.yml, deploy/90_master_roles.sh, tests/test_replay_engine.py (5 end-to-end scenarios + CLI) and tests/test_driver.py. 187 tests pass in the author's sandbox; the engine tests need a local PostgreSQL install and SKIP on Windows.
- UNVERIFIED (please test, this is the real-deployment path): `PgSql` (psycopg), `ProcessTarget`, `docker-compose.master.yml`, `deploy/90_master_roles.sh`. Steps:
  1. `pip install -r services/shoplite/requirements.txt uvicorn` into the venv (psycopg[binary], starlette, uvicorn).
  2. Add to `.env`: `POSTGRES_PASSWORD=<anything>` and `NW_ROLE_PASSWORD=<anything>`. Ensure `deploy/90_master_roles.sh` has LF endings (CRLF breaks it inside the Linux container).
  3. `docker compose -f docker-compose.master.yml down -v` then `up -d`; `docker compose -f docker-compose.master.yml logs postgres` must show all four migrations + role script applied without ERROR.
  4. `$env:NW_ROLE_PASSWORD='<same>'; .\venv\Scripts\python -m nightwatch.replay.cli --candidate v2fix --warm 20 --measure 100 --challenge 30` -> expect JSON with decision VERIFIED_REPLAY (if INCONCLUSIVE/REFUSED paste the whole JSON).
  5. Same with `--candidate v1r` -> expect decision REFUSED, reason BUSINESS_MISMATCH, with a `mismatch` object (the wrongly charged request).
  Windows note: ProcessTarget spawns `python -m uvicorn`; run the CLI from the repo root with the venv python. on shop.* functions, replay engine, agent loop, benchmark, frontend.

## Step 0 (one-time): the Makefile is write-protected for remote tools, so append these two targets yourself
Add `test-master-sql test-master-sql-docker` to the `.PHONY` line and append (recipe lines start with a TAB):

```
test-master-sql:
	deploy/run_master_sql_tests.sh

test-master-sql-docker:
	docker run --rm -v "$(CURDIR):/repo" -w /repo postgres:16 bash deploy/run_master_sql_tests.sh
```
If `make` is unavailable on Windows, run the docker command directly:
`docker run --rm -v "${PWD}:/repo" -w /repo postgres:16 bash deploy/run_master_sql_tests.sh`
Note: `deploy/run_master_sql_tests.sh` must keep LF line endings (it runs in Linux).

## Step 4 (agent loop) -- added
- DONE: nightwatch/agent/{probes,reasoning,provider,loop}.py, db/migrations/023_agent.sql (span attrs, obs.deploy, ctl.assess, ctl.open_child, read-only probe role), shop span batching (SPANS=1, SPAN_RUN_ID), tests/test_agent.py, tests/support/live.py. 199 tests pass in the author's sandbox (agent/engine tests need a local PostgreSQL install and SKIP on Windows).
- The model provider is a deterministic FakeProvider. No real LLM adapter exists yet (provider not chosen).
- Telemetry in tests is SYNTHETIC (SQL-generated); with SPANS=1 the real shop writes the same rows. Not yet exercised against the real driver.
- Please update `docker-compose.master.yml` check: it now mounts 023_agent.sql too. Re-run `docker compose -f docker-compose.master.yml down -v && up -d` and confirm no ERROR in postgres logs.
- Please also run the unit-level pure tests locally: `.\venv\Scripts\python -m pytest -q tests/test_agent.py::test_validators_directly tests/test_driver.py` (the rest skip without PostgreSQL).

## Step 5 (IncidentBench) -- added
- DONE: incidentbench/{cases,telemetry,truth,systems,runner,__main__}.py, docs/INCIDENTBENCH.md (frozen protocol + known weaknesses), db/migrations/024_more_releases.sql (v1ok, v3, v4 releases), results in incidentbench/results/run1/{RESULTS.md,rows.jsonl} (16 cases x S1/S2/S3 = 48 rows). 205 tests pass in the author's sandbox.
- docker-compose.master.yml now mounts 024_more_releases.sql too: re-run `docker compose -f docker-compose.master.yml down -v && up -d` and confirm no ERROR in postgres logs.
- Run1 was SCALED DOWN (measure=100 not 600, F p95 guardrail 5x). Please re-run the full protocol in Docker: `.\venv\Scripts\python -m incidentbench --out incidentbench/results/run2` (needs compose Postgres; check `__main__.py` for the Cluster/port settings, which target the sandbox's own cluster) and paste RESULTS.md.
- S2 is NOT_RUN (no LLM provider). S3 uses scripted FakeProvider. `AnthropicProvider` in nightwatch/agent/provider.py is UNVERIFIED (never called against the real API).
- Run `.\venv\Scripts\python -m pytest -q` and paste the summary line plus the first 40 lines of any failure.

## Step 6 (frontend) -- added
- DONE: frontend/{template.html,build.py,data/run_c1.json,dist/index.html}, scripts/record_demo.py. The page is ONE self-contained file (recorded run inlined, no external fonts/scripts/requests). Open `frontend/dist/index.html` in a browser, or `python frontend/build.py` to rebuild after editing template.html or data.
- The data is a genuine recording of case C1 (S3) from the author's sandbox (synthetic telemetry, scripted FakeProvider, scaled replay). Re-record against the Docker stack later with scripts/record_demo.py once a Docker-based runner exists (it currently uses the sandbox Cluster harness).
- Please open dist/index.html in Chrome and Edge, tab through it (keyboard focus), switch the theme button, narrow the window to ~390px, and report anything broken.

## Real LLM (added)
- `nightwatch/agent/provider.py` now has `OpenAICompatProvider` (OpenAI, Gemini, Grok through their OpenAI-compatible endpoints) and `from_env()`. UNVERIFIED against the real services; tested only against a local stub server.
- Env (PowerShell): `$env:NW_LLM='gemini'` (or `openai`/`grok`/`anthropic`), `$env:NW_MODEL='<model name from the vendor docs>'`, and the key in `GEMINI_API_KEY` / `OPENAI_API_KEY` / `XAI_API_KEY`. Never commit keys; `.env` is gitignored.
- Smoke test one call before any benchmark: `.\venv\Scripts\python -c "from nightwatch.agent.provider import from_env; print(from_env().complete('choose_candidate', {'candidates':['v1r','v2fix'],'excluded':[]}))"` -> expect a JSON object. Paste the output (redact nothing but the key, which is never printed).

## Where the LLM key goes (added)
Put these lines in `.env` in the repo root (git-ignored; the code reads it automatically, never prints it):
```
NW_LLM=gemini
NW_MODEL=<model name from Google AI Studio / Gemini API docs>
GEMINI_API_KEY=<your key>
```
Do NOT paste the key into chat, commits, README or screenshots.

## Port 5432 clash (added)
If a native PostgreSQL already holds 5432 (Windows), the compose host port is now configurable: `.env` has `NW_PG_PORT=5433` (compose publishes 127.0.0.1:5433 -> container 5432) and `NW_DB_PORT=5433` (the replay CLI reads it, and now loads `.env` itself). Do NOT stop the user's native PostgreSQL.

## LLM retries + fallback (added)
`OpenAICompatProvider` now retries 429/5xx/timeouts (4 attempts, 2/5/12/25 s backoff) and then tries `NW_MODEL_FALLBACK` (set in `.env`) the same way. The agent turns a persistent provider failure into an ESCALATION; the S2 baseline records it as NOT_RUN (an outage is not a decision). The first 503 came from Google ("model under high demand"), not from our setup.

## Real-deployment benchmark (added) -- `incidentbench/compose_main.py`
Runs IncidentBench against the docker-compose Postgres using psycopg (PgSql/PgStore). UNVERIFIED (first time on a real driver).
It WIPES telemetry/incident tables of that database; only run it on the compose DB. Needs `.env` (NW_ROLE_PASSWORD, POSTGRES_PASSWORD, NW_DB_PORT=5433) and the compose stack up.
Order (stop at the first failure and paste the exact error):
1. Quick check, no LLM, 2 cases: `.\venv\Scripts\python -m incidentbench.compose_main --scaled --cases C1,C4 --out incidentbench\results\win_check`
   Expect C1: S1 UNSAFE_ACTION (v1r), S3 SAFE_RESOLUTION (v2fix) after refusing v1r; C4: S3 CORRECT_ESCALATION. Paste the stderr lines + RESULTS.md.
2. Full protocol, no LLM: `... compose_main --out incidentbench\results\run2` (about 30-60 min; paste RESULTS.md).
3. With the real model: `... compose_main --llm --out incidentbench\results\run3_gemini` (uses NW_LLM/NW_MODEL from .env; paste RESULTS.md). Do this only after steps 1-2 pass.
Possible first-run snags: psycopg multi-statement execute in `telemetry.reset` (paste the error), role passwords, the compose DB port.

## LIVE end-to-end demo (added) -- `incidentbench/live_main.py`
The real shop service (SPANS=1) serves traffic on the compose DB: 60 s healthy release v1r, then 30 s of bad release v2. NightWatch detects the incident from the shop's own spans, proposes the rollback, replay REFUSES it, then a hotfix is VERIFIED. Exports the real records for the frontend. In the author's sandbox (psql stand-ins) this passes (tests/test_live_production.py, 155 s). UNVERIFIED on the real psycopg path. It WIPES telemetry/incident tables of the compose DB.
Order (stop at the first failure and paste the exact error; never print .env):
1. `.\venv\Scripts\python -m incidentbench.live_main --scaled --out frontend\data\run_live_check.json`  (about 4 min)
   Expect stderr lines: live traffic {healthy failed 0, bad failed > 0, spans ~ 900}, rounds [('v1r','REFUSED','BUSINESS_MISMATCH'), ('v2fix','VERIFIED_REPLAY',...)], wrote ... ; exit code 0.
2. Full protocol: `.\venv\Scripts\python -m incidentbench.live_main --out frontend\data\run_live.json`  then `.\venv\Scripts\python frontend\build.py` and open frontend\dist\index.html (it should now say the telemetry is real).
3. Optional real model: add `--llm` (uses .env Gemini settings). Expect model nondeterminism: if it picks something else first, paste the rounds line.
Note: frontend/build.py reads frontend/data/run_c1.json; to build from the live run tell the author, who will point it at run_live.json.

## Verifier stability experiment (added) -- run AFTER the live demo finishes (same database)
The replay CLI now takes `--repeat N` and more candidates (v1ok, v3, v4). In run2/H1 the verifier refused the correct rollback v1ok with RECOVERY_THRESHOLD (cause not yet known). To measure how often a known-good fix is wrongly refused on the Windows/Docker harness:
`.\venv\Scripts\python -m nightwatch.replay.cli --broken v4 --candidate v1ok --repeat 10 > incidentbench\results\stability_v1ok.json`  (about 40 min; the shop's JSON logs go to stdout too, so the JSON block you want is the last one; paste only that block)
Then the same for `--broken v2 --candidate v2fix --repeat 10`. Report the tally and failed_rules.

## Verifier latency guardrail fix (added, after run2 + the first live full run)
Finding: the old 1.2x p95 guardrail falsely refused correct fixes on this noisy host (run2/H1 v1ok; live full run v2fix; both failed_rules == ["f_p95_guardrail"], 0 failed requests). Healthy p95 itself varied 28-84 ms between calibration runs. Fix: default f_p95_mult is now 2.0 (verifier.py) and the healthy baseline is the MEDIAN of 3 calibration runs (engine.calibrate, recorded in evidence as p95_us_runs). `nightwatch.replay.cli --repeat` was removed (it could not work for VERIFIED runs); use `python -m incidentbench.stability_main` instead. `scripts/overnight.ps1` now runs: live demo, two stability experiments (8 replays each), then the full benchmark as run3 (~4 h total).

## Live run result + page (added)
First full-protocol live run with the fixed verifier PASSED on the real stack: rounds v1r REFUSED (BUSINESS_MISMATCH), v2fix VERIFIED_REPLAY (frontend/data/run_live.json). That file also held old receipts from earlier runs in the same database (export had no filter), so `scripts/filter_run.py` trimmed it to this run -> run_live_clean.json; `export_run(..., since=)` now filters at export time. Build the page with `python frontend\build.py run_live_clean.json`.
Stability partial (5 of 8, v1ok vs broken v4, interrupted): 3 VERIFIED, 1 INCONCLUSIVE (a healthy calibration run had a 1.6 s p95 -> UNHEALTHY_BASELINE), 1 REFUSED (F p95 1.37 s, 17x). Never a false VERIFIED; every deviation was host timing noise (calibration p95 ranged 35 ms to 1.6 s while the PC was in use). Re-run stability and run3 on an IDLE machine.
