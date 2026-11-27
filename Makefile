.PHONY: test test-fast test-sql bench-validate up down logs load demo-fault lint test-master-sql test-master-sql-docker

PY ?= python3

test:            ## everything: unit + e2e (real ShopLite processes) + SQL invariants on a throwaway Postgres
	$(PY) -m pytest -q

test-fast:       ## pure-Python invariants only (no subprocesses, no Postgres)
	$(PY) -m pytest -q --ignore=tests/test_shoplite_e2e.py --ignore=tests/test_sql_invariants.py

test-sql:
	deploy/run_sql_tests.sh

bench-validate:
	$(PY) -m bench.validate

up:              ## start ShopLite + Postgres + Prometheus (needs .env; cp .env.example .env)
	docker compose up -d --build

down:
	docker compose down -v

logs:
	docker compose logs -f gateway orders payments

load:            ## 30 s of seeded healthy traffic against the gateway
	$(PY) -m bench.loadgen --target http://127.0.0.1:8000 --seed 1101 --rps 20 --duration 30

lint:
	ruff check . && mypy nightwatch bench

test-master-sql:
	deploy/run_master_sql_tests.sh

test-master-sql-docker:
	docker run --rm -v "$(CURDIR):/repo" -w /repo postgres:16 bash deploy/run_master_sql_tests.sh
