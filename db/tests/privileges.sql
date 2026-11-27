-- Run as superuser AFTER migration + 99_grants.sh. Verifies least privilege via SET LOCAL ROLE.
\set ON_ERROR_STOP on
BEGIN;
CREATE OR REPLACE FUNCTION pg_temp.expect_error_as(who text, sql text, code text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE format('SET LOCAL ROLE %I', who);
  EXECUTE sql;
  RAISE EXCEPTION 'expected SQLSTATE % as % but succeeded: %', code, who, sql;
EXCEPTION WHEN OTHERS THEN
  IF SQLSTATE <> code THEN
    RAISE EXCEPTION 'expected % as % got % (%) for: %', code, who, SQLSTATE, SQLERRM, sql;
  END IF;
END $$;

INSERT INTO incidents (id, fingerprint) VALUES ('00000000-0000-0000-0000-0000000000aa', 'fp-priv-test-1');

-- nw_app: cannot write the event log or incident state directly...
SELECT pg_temp.expect_error_as('nw_app', $q$INSERT INTO incident_events (incident_id, seq, kind, idempotency_key, lease_epoch, payload, payload_hash)
  VALUES ('00000000-0000-0000-0000-0000000000aa', 1, 'LOCALIZER_RESULT', 'key-direct-0001', 0, '{}', 'x')$q$, '42501');
SELECT pg_temp.expect_error_as('nw_app', $q$UPDATE incidents SET state = 'VERIFIED'$q$, '42501');
SELECT pg_temp.expect_error_as('nw_app', $q$UPDATE incidents SET lease_epoch = 99$q$, '42501');
SELECT pg_temp.expect_error_as('nw_app', $q$DELETE FROM incident_events$q$, '42501');
SELECT pg_temp.expect_error_as('nw_app', $q$UPDATE log_templates SET skeleton = 'x'$q$, '42501');
-- ...but can use the sanctioned write path.
DO $$
DECLARE r record;
BEGIN
  SET LOCAL ROLE nw_app;
  SELECT * INTO r FROM nw_claim_next('worker-priv', interval '30 seconds');
  ASSERT r.out_epoch = 1;
  SELECT * INTO r FROM nw_append_event('00000000-0000-0000-0000-0000000000aa', 1, 'LOCALIZER_RESULT',
        'key-fn-write-001', 1, '{"ambiguous": false}');
  ASSERT r.out_seq = 1;
  RESET ROLE;
END $$;

-- nw_probe: structured views only, and nothing else.
DO $$ BEGIN SET LOCAL ROLE nw_probe; PERFORM count(*) FROM v_log_events; PERFORM count(*) FROM v_deploys; RESET ROLE; END $$;
SELECT pg_temp.expect_error_as('nw_probe', $q$SELECT raw_message FROM log_events$q$, '42501');
SELECT pg_temp.expect_error_as('nw_probe', $q$SELECT * FROM log_events$q$, '42501');
SELECT pg_temp.expect_error_as('nw_probe', $q$SELECT * FROM incident_events$q$, '42501');
SELECT pg_temp.expect_error_as('nw_probe', $q$SELECT * FROM llm_cache$q$, '42501');
SELECT pg_temp.expect_error_as('nw_probe', $q$INSERT INTO deploys VALUES ('c-evil1','orders','deploy', now(), 'x')$q$, '42501');
SELECT pg_temp.expect_error_as('nw_probe', $q$SELECT * FROM nw_append_event('00000000-0000-0000-0000-0000000000aa', 2, 'PROBE_INTENT', 'key-probe-write1', 1, '{}')$q$, '42501');
ROLLBACK;
\echo 'PRIVILEGES: ALL PASSED'
