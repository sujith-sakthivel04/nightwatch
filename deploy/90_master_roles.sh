#!/usr/bin/env bash
# Runs inside the postgres container AFTER the migrations (docker-entrypoint-initdb.d, alphabetical order).
set -euo pipefail
: "${NW_ROLE_PASSWORD:?set NW_ROLE_PASSWORD}"
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" <<SQL
ALTER ROLE nw_agent  LOGIN PASSWORD '${NW_ROLE_PASSWORD}';
ALTER ROLE nw_runner LOGIN PASSWORD '${NW_ROLE_PASSWORD}';
ALTER ROLE nw_shop   LOGIN PASSWORD '${NW_ROLE_PASSWORD}';
ALTER ROLE nw_reader LOGIN PASSWORD '${NW_ROLE_PASSWORD}';
ALTER ROLE nw_probe2 LOGIN PASSWORD '${NW_ROLE_PASSWORD}';
ALTER ROLE nw_operator LOGIN PASSWORD '${NW_ROLE_PASSWORD}';
ALTER ROLE nw_executor LOGIN PASSWORD '${NW_ROLE_PASSWORD}';
SQL
