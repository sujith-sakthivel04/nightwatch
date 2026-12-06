# Submission copy

Plain text for the form and the Bitsbee Tree page. Every claim maps to `README.md`, `docs/INCIDENTBENCH.md`, `docs/H3_FREEZE.md` or `docs/THREAT_MODEL.md`.

## Project description (under 150 words)

NightWatch is an on-call assistant that asks one question before anything touches production: should I trust this fix? When checkout breaks after a release, it detects the incident from request telemetry, registers its hypotheses before probing, and lets a model propose a fix. It does not trust the proposal. It replays the same recorded workload against the broken release, a control and the candidate on a real PostgreSQL, and an independent price oracle recomputes every basket. In our demo shop the obvious rollback returns HTTP 200 while charging some baskets one minor unit too much; NightWatch refuses it, then verifies the real fix. A human approves the receipt and a separate role applies it, against a simulated runtime. IncidentBench, a 16-case benchmark, scores whether systems act safely. All data is synthetic.

## What is novel

- **The verdict comes from replay plus an independent ledger, not from dashboards or the model.** It catches a rollback whose HTTP status is green but whose charges are wrong, which the runbook baseline applied in 5 of 16 benchmark cases.
- **Predictions are registered in the database before evidence is looked at.** The database refuses an observation that has no earlier registered prediction, so evidence cannot be fitted after the fact.
- **Separation of duty is enforced by the database, not by convention.** The agent can verify but not approve; an operator approves one receipt by its digest; a third role applies it. Every step goes into a hash-chained log, and postmortems are generated from those records.

## Honest limits

- **Synthetic data, one author.** I designed every case and every system, and the benchmark is a self-benchmark; the 16-case headline run used a scripted model, so it measures the verifier and agent loop, not LLM quality.
- **With a real model (Gemini) NightWatch was safe but too cautious in runs 4-9:** 0 unsafe actions, but it escalated instead of fixing C1, C2 and H1 every time. After adding a contrast rule, one run (run10) resolved them. It is a single sample, and prompt and rule changed together.
- **The executor applies to a simulated runtime.** No release was ever applied to a real cluster. The console is a localhost tool with one shared token, no accounts and no TLS.
- **Thresholds and evidence were tuned after seeing results.** The latency guardrail went from 1.2x to 2.0x after a noisy run (disclosed in `docs/INCIDENTBENCH.md`). The false-accept experiment found 0 in 26 replays of known-bad candidates, but those repeat one seeded workload and are not a rate.
- **Narrow diagnosis.** Four probes, and only a bad deploy has a remediation playbook; config errors, slow dependencies and retry storms are escalated to a human. Replay compares releases of one service and does not model the payment provider.

## Bitsbee Tree page text

**Title:** NightWatch: should I trust this fix? An on-call assistant that proves a fix before it applies it.

**Intro:** When checkout breaks after a release, a rollback can look healthy (HTTP 200, green dashboards) while charging some customers the wrong amount. NightWatch replays the incident's workload against the broken release, a control and the proposed fix, checks every basket against an independent price calculation, and only then lets a human approve the exact verified result. Built for Homingo Hackathon Edition 01, track B3.

**Order of the page:** demo video, GitHub repository, IncidentBench scorecard, architecture diagram, run-it-yourself snippet.

**Scorecard (synthetic data, 16 cases, scripted model):** runbook baseline 9 of 16 correct with 5 unsafe actions; NightWatch 16 of 16 with 0 unsafe actions. Source: `incidentbench/results/run3/RESULTS.md` and the README. Limits are listed next to the table, not below the fold.

**Links:**
- Repository: https://github.com/sujith-sakthivel04/nightwatch
- Live showcase (optional deployment): https://sujith-sakthivel04.github.io/nightwatch/
- Video (YouTube, unlisted): https://youtu.be/sv1BqOhTj2I
- Pitch deck (PDF on Drive): https://drive.google.com/file/d/17pQZS9ifaejQ-kLDqeretZTZlXMipfy5/view?usp=sharing
- Run it yourself: `README.md`, "Demo in one command" (Windows, Docker, Python 3.12+)

**Notes for readers:** the runtime behind the Execute button is simulated. All data is synthetic. Claude (Anthropic) was used as a coding assistant; the author reviewed, ran and committed the work (README, "How this was built"). The Tree page is a hub only: nothing in the product depends on it, and the same links are in the repository.
