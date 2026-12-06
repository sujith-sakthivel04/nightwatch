#!/usr/bin/env bash
# Throwaway PostgreSQL: apply 010 + 020, run db/tests/master_tests.sql, then a real two-session seal race.
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"
PGBIN="$(ls -d /usr/lib/postgresql/*/bin 2>/dev/null | sort -V | tail -1)"
[ -n "$PGBIN" ] || { echo "no PostgreSQL server binaries found"; exit 2; }
if [ "$(id -u)" = "0" ]; then
  # postgres cannot traverse a private home directory (e.g. /home/runner), so run from a world-readable copy of what the script needs.
  STAGE="$(mktemp -d)"; cp -r "$REPO/deploy" "$REPO/db" "$STAGE/"; chmod -R a+rX "$STAGE"
  rc=0; runuser -u postgres -- bash "$STAGE/deploy/run_master_sql_tests.sh" "$@" || rc=$?
  rm -rf "$STAGE"; exit $rc
fi
TMP="$(mktemp -d)"; PORT="${NW_TEST_PGPORT:-54330}"
cleanup() { "$PGBIN/pg_ctl" -D "$TMP/data" -m immediate stop >/dev/null 2>&1 || true; rm -rf "$TMP"; }
trap cleanup EXIT
"$PGBIN/initdb" -D "$TMP/data" -A trust -U postgres >/dev/null
"$PGBIN/pg_ctl" -D "$TMP/data" -o "-p $PORT -k $TMP -c listen_addresses=''" -l "$TMP/log" -w start >/dev/null
PSQL=("$PGBIN/psql" -h "$TMP" -p "$PORT" -U postgres -d nw_master -v ON_ERROR_STOP=1 -q)
"$PGBIN/psql" -h "$TMP" -p "$PORT" -U postgres -q -c "CREATE DATABASE nw_master"
"${PSQL[@]}" -f "$REPO/db/migrations/010_master_ctl.sql"
"${PSQL[@]}" -f "$REPO/db/migrations/020_master_procedures.sql"
"${PSQL[@]}" -f "$REPO/db/tests/master_tests.sql" | tail -1

# Seal race: a writer holding the shared guard lock must finish before the seal returns; nothing enters afterwards.
"${PSQL[@]}" -c "SELECT shop.open_run('00000000-0000-0000-0000-0000000000aa')" >/dev/null
( "${PSQL[@]}" -c "BEGIN; SELECT shop.begin_checkout('00000000-0000-0000-0000-0000000000aa','00000000-0000-0000-0000-0000000000ab','[{\"s\":1}]',500,'INR'); SELECT pg_sleep(1.5); COMMIT;" >/dev/null ) &
sleep 0.4
START=$(date +%s.%N)
"${PSQL[@]}" -c "SELECT shop.seal_run('00000000-0000-0000-0000-0000000000aa')" >/dev/null
END=$(date +%s.%N); wait
ELAPSED=$(awk -v a="$START" -v b="$END" 'BEGIN{printf "%.3f", b-a}')
awk -v e="$ELAPSED" 'BEGIN{ exit !(e>0.8) }' || { echo "seal did not wait for the in-flight writer (${ELAPSED}s)"; exit 1; }
[ "$("${PSQL[@]}" -At -c "SELECT count(*) FROM shop.intent WHERE run='00000000-0000-0000-0000-0000000000aa'")" = "1" ] || { echo "in-flight write lost"; exit 1; }
out=$("${PSQL[@]}" -c "SELECT shop.begin_checkout('00000000-0000-0000-0000-0000000000aa','00000000-0000-0000-0000-0000000000ac','[{\"s\":1}]',500,'INR')" 2>&1 || true)
case "$out" in *"run is sealed"*) ;; *) echo "late write was not refused: $out"; exit 1;; esac
echo "SEAL RACE: PASSED (seal waited ${ELAPSED}s, late write refused)"
