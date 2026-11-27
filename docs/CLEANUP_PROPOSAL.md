# Repo cleanup proposal (nothing deleted yet)

The repo has no commits, so deleted files cannot be recovered from git. Nothing below has been removed. Approve, trim or reject.

## Still used (keep)
`nightwatch/{verifier,ledger,oracle,cusum,sanitize}.py`, `nightwatch/replay/`, `nightwatch/agent/`, `incidentbench/`, `frontend/`,
`services/shoplite/shoplite/{shop,store,catalog}.py` and `common/{logs,tracing,metrics}.py` (the real shop used by replay),
`db/migrations/010-024`, `docker-compose.master.yml`, `deploy/{90_master_roles.sh,run_master_sql_tests.sh}`, tests for the above.

## Phase 1 legacy, referenced only by its own tests (checked by grep)
| Path | Why it is legacy |
|---|---|
| `nightwatch/states.py`, `eventlog.py`, `contracts.py`, `slo_gate.py`, `ast_gate.py` | replaced by the Postgres state machine and the replay verifier; imported only by their own tests |
| `tests/test_states.py`, `test_eventlog.py`, `test_contracts.py`, `test_slo_gate.py`, `test_ast_gate.py` | test the files above |
| `bench/` (`loadgen.py`, `schema.py`, `validate.py`, `scenarios/*.yaml`) | Phase 1 scenario runner; not imported by `nightwatch/`, `incidentbench/` or `scripts/` |
| `tests/test_scenarios.py`, `tests/test_faults_and_loadgen.py` | test `bench/` and the old fault parser |
| `services/shoplite/shoplite/app.py`, `common/config.py`, `common/faults.py`, `services/shoplite/Dockerfile` | old gateway/orders/payments service; the new shop does not import them |
| `docker-compose.yml`, `deploy/{00_roles.sh,99_grants.sh,prometheus.yml,run_sql_tests.sh}` | old multi-service stack |
| `db/migrations/001_init.sql`, `tests/test_sql_invariants.py`, `tests/test_shoplite_e2e.py` | old schema and its tests |
| `Makefile` targets `up`, `down`, `logs`, `load`, `bench-validate`, `test-sql` | call the old stack |
| `docs/SPEC.md`, `docs/SPEC_v5.md` | superseded by `docs/MASTER_SPEC_chatgpt_rounds1-3.md`; could be kept for history |

## Risks
- After removal run `python -m pytest -q` on the real stack; any test that breaks was relying on something not found by grep.
- `docs/README_phase1.md` already keeps the old README text.
- If you want to keep any of it for the demo story, say which and I will leave it.
