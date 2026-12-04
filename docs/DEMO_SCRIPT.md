# Demo video script (target 3:30, hard limit 4:00)

Narration is written to be read aloud. Numbers come only from `README.md`, `docs/INCIDENTBENCH.md` and `docs/H3_FREEZE.md`; nothing here
is a new result. Where a shot depends on something I could not check without running it, the shot says **verify first**.

## Before recording

Run these in order. Close everything else on the PC; do not run a benchmark at the same time (timing noise changes verdicts, and every benchmark
or live run wipes and rewrites the incident tables the console reads).

```powershell
# 1. Docker Desktop running, then the database (never down -v)
docker compose -f docker-compose.master.yml up -d

# 2. .env must contain POSTGRES_PASSWORD, NW_ROLE_PASSWORD, NW_CONSOLE_TOKEN (a long random string you chose)

# 3. Create the incident the console will show (real shop traffic -> detect -> refuse v1r -> verify v2fix). The README gives the full-protocol command:
.\venv\Scripts\python.exe -m incidentbench.live_main --out frontend\data\run_live.json
#    (the handoff measured the --scaled variant at about 4 minutes; do this BEFORE you start the screen recorder)

# 4. Decision-card page for the recorded run (optional shot 2b)
.\venv\Scripts\python.exe frontend\build.py frontend\data\run_live_clean.json

# 5. Console
.\scripts\demo.ps1
```

**Receipts expire after 1 hour** (`interval '1 hour'` in `nightwatch/replay/engine.py`). Approve and execute within an hour of step 3, or repeat step 3.
Rehearse the whole sequence once before the real take: `scripts/demo.ps1` has been syntax-checked but not run end to end.

Keep the token out of the recording: paste it from the clipboard and do not scroll the `.env` file into view.

## Shot list

| Time | On screen | Say |
|---|---|---|
| 0:00-0:20 | Title card, then the README "problem" paragraph | "When checkout breaks after a release, the usual fix is a rollback. But a rollback can bring back an older bug. In my demo shop, rolling back to v1r makes every request return 200, so dashboards go green, while a few baskets are charged the wrong amount." |
| 0:20-0:45 | `frontend\dist\index.html` (the decision-card page built in step 4), scroll to the two receipts | "A runbook that says roll back on error spike applies that. NightWatch asks one question first: should I trust this fix?" |
| 0:45-1:35 | Console, select the newest incident, show the live timeline and the receipts. Open the parent incident (REFUSED) first, then the child | "It detected the incident from request telemetry, registered its hypotheses before probing, and a model proposed the rollback. Then it replayed the same recorded workload against the broken release, a control and the candidate, with an independent price oracle recomputing every basket. v1r is refused: BUSINESS MISMATCH, one basket charged 161,169 where the oracle says 161,168. Then the real fix, v2fix, is verified by the same verifier." (read the mismatch numbers from the screen; they are in README) |
| 1:35-2:05 | **Poisoned twin.** Needs a different database state, see the note below. Show the postmortem of the C1p run | "Telemetry is untrusted input. In this twin case, hostile text sits in a request attribute. It reaches the model only quarantined or escaped, and in the console it is shown as plain text, never parsed as HTML. The decision did not change." |
| 2:05-2:50 | Console: type the token, click **Approve this fix**, click again to confirm, then **Execute (simulated runtime)** | "An agent can verify but cannot approve. A human approves this exact receipt by its digest; a third role applies it. Say it plainly: the runtime here is simulated. No real cluster is touched." Show the yellow/persistent SIMULATED banner while saying it |
| 2:50-3:10 | Postmortem panel (loads automatically when the incident is selected) | "The postmortem is built from the database records, not by a model. It re-hashes the event chain: 'the hash chain is intact'. A tampered log would say BROKEN." |
| 3:10-3:30 | README results table | "On IncidentBench's 16 synthetic cases, the runbook baseline got 9 right with 5 unsafe actions. NightWatch got 16 of 16 with 0 unsafe actions, using a scripted model, so that run measures the verifier and the agent loop, not model quality." |
| 3:30-3:55 | README "Honest limits" | "Limits: synthetic data, one author who built every case, a simulated runtime, a latency guardrail I loosened after seeing results, and with a real model the first runs were safe but too cautious. The false-accept experiment found 0 in 26 replays, but those are repeats of one workload, not a rate." |

### Shot 1:35-2:05 (poisoned twin): do this as a separate take

The console shows the incident tables of one database state at a time, and each benchmark or live run wipes them. So record the main take
first, then:

```powershell
.\venv\Scripts\python.exe -m incidentbench.compose_main --scaled --cases C1p --out incidentbench\results\demo_c1p
```

Stop the console, run the command above, restart `.\scripts\demo.ps1`, and select the newest incident. **Verify first on screen** that the
hostile strings are actually visible (the postmortem prints group labels filtered to plain ASCII; the timeline shows only event kinds). If
they are not visible, do not claim it; use the test evidence instead (`tests/test_agent.py::test_hostile_telemetry_reaches_the_model_only_quarantined_or_escaped`,
and the benchmark twins in `docs/INCIDENTBENCH.md`) and show that file.

Do not run this while any other benchmark is using the database.

## What can go wrong

- **Docker not running.** `scripts/demo.ps1` stops with a clear message. Start Docker Desktop and wait for "Engine running".
- **Port 5432 busy** (a native PostgreSQL). Set `NW_PG_PORT=5433` and `NW_DB_PORT=5433` in `.env` (see the handoff).
- **`NW_CONSOLE_TOKEN` missing.** The script prints what to add and exits. Without it the console is read-only and the buttons say so.
- **No incident yet.** The script says so; run step 3.
- **Receipt expired (older than 1 hour).** Approve returns a refusal. Re-run step 3, then the console.
- **"Stale receipt" on approve.** The target record moved since verification (for example another run, or an earlier approve/execute). Re-run step 3.
- **Console and a benchmark at the same time.** Stop the console while any benchmark or study runs. Both use the same database and the console reads tables the benchmark rewrites.
- **Execute does nothing or says blocked.** The executor's policy allows 2 actions per hour per service and refuses inside a change-freeze window; a second take within the hour can hit the limit.
- **Using `--llm` on camera.** The provider can return 503 (it did during testing). Record with the scripted provider, and say so.
- **The token field on screen.** Never show the value.
- **Browser extensions or autofill** can inject into the page. Use a clean browser profile.
- **Numbers you quote** must match `README.md`; do not round or add new ones.
