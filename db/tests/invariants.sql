-- Run with: psql -v ON_ERROR_STOP=1 -f db/tests/invariants.sql <db with 001_init.sql applied>
-- Every block must either succeed silently or raise; a failed assertion aborts the run.
\set ON_ERROR_STOP on
BEGIN;

CREATE OR REPLACE FUNCTION pg_temp.expect_error(sql text, code text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE sql;
  RAISE EXCEPTION 'expected SQLSTATE % but statement succeeded: %', code, sql;
EXCEPTION WHEN OTHERS THEN
  IF SQLSTATE <> code THEN
    RAISE EXCEPTION 'expected SQLSTATE % got % (%) for: %', code, SQLSTATE, SQLERRM, sql;
  END IF;
END $$;

INSERT INTO incidents (id, fingerprint) VALUES ('00000000-0000-0000-0000-000000000001', 'fp-orders-0001');

-- claim -> epoch 1
DO $$
DECLARE r record;
BEGIN
  SELECT * INTO r FROM nw_claim_next('worker-A', interval '45 seconds');
  ASSERT r.out_epoch = 1, 'first claim must yield epoch 1';
END $$;

-- 1. a legal first transition works, and sequence starts at 1
DO $$
DECLARE r record;
BEGIN
  SELECT * INTO r FROM nw_append_event('00000000-0000-0000-0000-000000000001', 1, 'LOCALIZER_RESULT',
        'key-loc-00000001', 1, '{"ambiguous": false}');
  ASSERT r.out_seq = 1 AND NOT r.out_deduplicated, 'first append';
  SELECT * INTO r FROM nw_append_event('00000000-0000-0000-0000-000000000001', 2, 'STATE_CHANGED',
        'key-st-loc-00001', 1, '{"from":"DETECTED","to":"LOCALIZED"}');
  ASSERT r.out_seq = 2, 'state change appended';
  ASSERT (SELECT state FROM incidents WHERE id = '00000000-0000-0000-0000-000000000001') = 'LOCALIZED';
END $$;

-- 2. idempotent replay: same key + same payload returns the original seq, no duplicate row
DO $$
DECLARE r record;
BEGIN
  SELECT * INTO r FROM nw_append_event('00000000-0000-0000-0000-000000000001', 99, 'STATE_CHANGED',
        'key-st-loc-00001', 1, '{"from":"DETECTED","to":"LOCALIZED"}');
  ASSERT r.out_seq = 2 AND r.out_deduplicated, 'replay must deduplicate';
  ASSERT (SELECT count(*) FROM incident_events WHERE incident_id = '00000000-0000-0000-0000-000000000001') = 2;
END $$;

-- 3. same key, different payload => NW003
SELECT pg_temp.expect_error($q$SELECT * FROM nw_append_event('00000000-0000-0000-0000-000000000001', 3,
  'STATE_CHANGED', 'key-st-loc-00001', 1, '{"from":"DETECTED","to":"ESCALATED","reason":"BUDGET_EXCEEDED"}')$q$, 'NW003');

-- 4. sequence conflict => NW002
SELECT pg_temp.expect_error($q$SELECT * FROM nw_append_event('00000000-0000-0000-0000-000000000001', 7,
  'HYPOTHESES_PROPOSED', 'key-hyp-0000001', 1, '{}')$q$, 'NW002');

-- 5. illegal transition (LOCALIZED -> GATED) => NW004
SELECT pg_temp.expect_error($q$SELECT * FROM nw_append_event('00000000-0000-0000-0000-000000000001', 3,
  'STATE_CHANGED', 'key-bad-trans-01', 1, '{"from":"LOCALIZED","to":"GATED"}')$q$, 'NW004');

-- 6. payload.from not matching current state => NW004
SELECT pg_temp.expect_error($q$SELECT * FROM nw_append_event('00000000-0000-0000-0000-000000000001', 3,
  'STATE_CHANGED', 'key-bad-from-001', 1, '{"from":"DETECTED","to":"LOCALIZED"}')$q$, 'NW004');

-- 7. fencing: lease expires, worker-B takes over (epoch 2); worker-A's late write is rejected
UPDATE incidents SET lease_expires_at = now() - interval '1 second'
 WHERE id = '00000000-0000-0000-0000-000000000001';
DO $$
DECLARE r record;
BEGIN
  SELECT * INTO r FROM nw_claim_next('worker-B', interval '45 seconds');
  ASSERT r.out_epoch = 2, 'takeover must bump the epoch';
  ASSERT NOT nw_heartbeat('00000000-0000-0000-0000-000000000001', 'worker-A', 1, interval '45 seconds'),
         'zombie heartbeat must fail';
  ASSERT nw_heartbeat('00000000-0000-0000-0000-000000000001', 'worker-B', 2, interval '45 seconds');
END $$;
SELECT pg_temp.expect_error($q$SELECT * FROM nw_append_event('00000000-0000-0000-0000-000000000001', 3,
  'HYPOTHESES_PROPOSED', 'key-zombie-0001', 1, '{}')$q$, 'NW001');

-- 8. a live lease is not claimable by another worker (SKIP LOCKED / lease check)
DO $$
DECLARE n integer;
BEGIN
  SELECT count(*) INTO n FROM nw_claim_next('worker-C', interval '45 seconds');
  ASSERT n = 0, 'live lease must not be claimable';
END $$;

-- 9. ESCALATED requires a reason (CHECK constraint), and terminal states are immutable
SELECT pg_temp.expect_error($q$SELECT * FROM nw_append_event('00000000-0000-0000-0000-000000000001', 3,
  'STATE_CHANGED', 'key-esc-noreason1', 2, '{"from":"LOCALIZED","to":"ESCALATED"}')$q$, '23514');
DO $$
DECLARE r record;
BEGIN
  SELECT * INTO r FROM nw_append_event('00000000-0000-0000-0000-000000000001', 3, 'STATE_CHANGED',
        'key-esc-reason-001', 2, '{"from":"LOCALIZED","to":"ESCALATED","reason":"INSUFFICIENT_EVIDENCE"}');
  ASSERT (SELECT terminal_reason FROM incidents WHERE id = '00000000-0000-0000-0000-000000000001')
         = 'INSUFFICIENT_EVIDENCE';
END $$;
SELECT pg_temp.expect_error($q$SELECT * FROM nw_append_event('00000000-0000-0000-0000-000000000001', 4,
  'HYPOTHESES_PROPOSED', 'key-after-term-01', 2, '{}')$q$, 'NW006');
DO $$
DECLARE r record;
BEGIN  -- the one exception: a human approval can still be recorded after the run ended
  SELECT * INTO r FROM nw_append_event('00000000-0000-0000-0000-000000000001', 4, 'APPROVAL_GRANTED',
        'key-approval-001', 2, '{"by":"approver-1"}');
  ASSERT r.out_seq = 4;
END $$;

-- 10. append-only: UPDATE / DELETE / TRUNCATE are rejected
SELECT pg_temp.expect_error($q$UPDATE incident_events SET payload = '{}'$q$, 'NW099');
SELECT pg_temp.expect_error($q$DELETE FROM incident_events$q$, 'NW099');
SELECT pg_temp.expect_error($q$TRUNCATE incident_events$q$, 'NW099');

-- 11. one active incident per fingerprint; a terminal one frees the fingerprint
INSERT INTO incidents (id, fingerprint) VALUES ('00000000-0000-0000-0000-000000000002', 'fp-orders-0001');
SELECT pg_temp.expect_error($q$INSERT INTO incidents (id, fingerprint)
  VALUES ('00000000-0000-0000-0000-000000000003', 'fp-orders-0001')$q$, '23505');

ROLLBACK;
\echo 'SQL INVARIANTS: ALL PASSED'
