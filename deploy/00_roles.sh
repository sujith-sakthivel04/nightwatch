#!/bin/sh
# Runs once at Postgres first start (mounted into /docker-entrypoint-initdb.d, before the SQL files).
# Creates the two least-privilege roles. Passwords come from the environment, never from SQL files.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<SQL
CREATE ROLE nw_app   LOGIN PASSWORD '${NW_APP_PASSWORD}';
CREATE ROLE nw_probe LOGIN PASSWORD '${NW_PROBE_PASSWORD}';
GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO nw_app, nw_probe;
SQL
