#!/usr/bin/env bash
# Spin up a throwaway PostgreSQL cluster, apply the migration, run db/tests/invariants.sql.
# Usage: deploy/run_sql_tests.sh   (needs PostgreSQL 16 server binaries; runs as non-root)
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PGBIN="$(ls -d /usr/lib/postgresql/*/bin | sort -V | tail -1)"
if [ "$(id -u)" = "0" ]; then
  # postgres cannot traverse a private home directory (e.g. /home/runner), so run from a world-readable copy of what the script needs.
  STAGE="$(mktemp -d)"; cp -r "$REPO/deploy" "$REPO/db" "$STAGE/"; chmod -R a+rX "$STAGE"
  rc=0; runuser -u postgres -- bash "$STAGE/deploy/run_sql_tests.sh" "$@" || rc=$?
  rm -rf "$STAGE"; exit $rc
fi
TMP="$(mktemp -d)"; PORT="${NW_TEST_PGPORT:-54329}"
cleanup() { "$PGBIN/pg_ctl" -D "$TMP/data" -m immediate stop >/dev/null 2>&1 || true; rm -rf "$TMP"; }
trap cleanup EXIT
"$PGBIN/initdb" -D "$TMP/data" -A trust -U postgres >/dev/null
"$PGBIN/pg_ctl" -D "$TMP/data" -o "-p $PORT -k $TMP -c listen_addresses=''" -l "$TMP/log" -w start >/dev/null
PSQL=("$PGBIN/psql" -h "$TMP" -p "$PORT" -U postgres -v ON_ERROR_STOP=1 -q)
"${PSQL[@]}" -c "CREATE DATABASE nw_test" 
"${PSQL[@]}" -d nw_test -c "CREATE ROLE nw_app LOGIN" -c "CREATE ROLE nw_probe LOGIN"
"${PSQL[@]}" -d nw_test -f "${NW_MIGRATION:-$REPO/db/migrations/001_init.sql}"
"${PSQL[@]}" -d nw_test -o /dev/null -f "$REPO/db/tests/invariants.sql"
# Least-privilege phase: apply the same grants the compose stack applies, then test them.
POSTGRES_USER=postgres POSTGRES_DB=nw_test PGHOST="$TMP" PGPORT="$PORT" bash "$REPO/deploy/99_grants.sh"
"${PSQL[@]}" -d nw_test -o /dev/null -f "$REPO/db/tests/privileges.sql"
# Role-level settings only apply to real logins, so test those with real connections as nw_probe.
PROBE=("$PGBIN/psql" -h "$TMP" -p "$PORT" -U nw_probe -d nw_test -At -q)
[ "$("${PROBE[@]}" -c 'SHOW default_transaction_read_only')" = "on" ] || { echo "probe not read-only"; exit 1; }
[ "$("${PROBE[@]}" -c 'SHOW statement_timeout')" = "2s" ] || { echo "probe has no 2s timeout"; exit 1; }
out=$("${PROBE[@]}" -c "INSERT INTO deploys VALUES ('c-evil2','orders','deploy', now(), 'x')" 2>&1 || true)
case "$out" in *"read-only transaction"*) ;; *) echo "probe write was not blocked: $out"; exit 1;; esac
out=$("${PROBE[@]}" -c "SELECT pg_sleep(5)" 2>&1 || true)
case "$out" in *"statement timeout"*) ;; *) echo "probe timeout not enforced: $out"; exit 1;; esac
echo "PROBE ROLE SETTINGS: ALL PASSED"
