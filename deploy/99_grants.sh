#!/bin/sh
# Runs after migrations. Least privilege:
#   nw_app   : may create incidents/evidence/cache/ingest rows and READ everything, but has no direct
#              write access to incident_events or incident state. It writes events ONLY via the
#              SECURITY DEFINER functions (nw_append_event / nw_claim_next / nw_heartbeat).
#   nw_probe : SELECT on v_log_events and v_deploys only (granted inside 001_init.sql), read-only
#              transactions, 2 s statement timeout. It cannot see raw_message or any free text.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
GRANT USAGE ON SCHEMA public TO nw_app, nw_probe;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO nw_app;
GRANT INSERT ON incidents, evidence, llm_cache, llm_calls, log_templates, log_events, deploys TO nw_app;
GRANT UPDATE (quarantined) ON log_templates TO nw_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO nw_app;
GRANT EXECUTE ON FUNCTION nw_append_event(uuid, integer, event_kind, text, bigint, jsonb),
                          nw_claim_next(text, interval),
                          nw_heartbeat(uuid, text, bigint, interval) TO nw_app;
SQL
