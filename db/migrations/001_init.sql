-- NightWatch event-sourced schema (PostgreSQL 16, no extensions required).
--
-- Structural invariants enforced HERE (cannot be bypassed by application bugs):
--   * fencing epoch      : a worker that lost its lease can never append (NW001)
--   * sequence           : optimistic concurrency, gap-free per incident   (NW002)
--   * idempotency        : same key + same payload => deduplicated; different payload => NW003
--   * legal transitions  : table-driven, mirrors nightwatch/states.py       (NW004)
--   * terminal immutable : VERIFIED/ESCALATED/ABORTED accept only APPROVAL_GRANTED (NW006)
--   * append-only        : UPDATE/DELETE/TRUNCATE on events and evidence rejected (NW099)
-- Semantic evidence-ladder preconditions live in Python (nightwatch/states.py).

CREATE TYPE incident_state AS ENUM
  ('DETECTED','LOCALIZED','HYPOTHESIZED','FALSIFYING','REPLAYING','GATED','VERIFIED','ESCALATED','ABORTED');

CREATE TYPE escalation_reason AS ENUM
  ('LLM_UNAVAILABLE','LLM_INVALID_OUTPUT','AMBIGUOUS_UNRESOLVED','INSUFFICIENT_EVIDENCE',
   'BUDGET_EXCEEDED','UNFIXABLE_EXTERNAL','POLICY_BLOCKED','GATE_FAILED','REPLAY_INCONCLUSIVE',
   'WORKER_RECOVERY_FAILED','ABORTED_BY_OPERATOR');

CREATE TYPE event_kind AS ENUM
  ('STATE_CHANGED','LOCALIZER_RESULT','HYPOTHESES_PROPOSED','PROBE_PREREGISTERED','PROBE_INTENT',
   'PROBE_RESULT','REPLAY_INTENT','REPLAY_RESULT','VERDICT_ACCEPTED','REMEDIATION_PROPOSED',
   'GATE_RESULT','APPROVAL_GRANTED');

-- ------------------------------------------------------------------ legal transitions
CREATE TABLE legal_transitions (
  from_state incident_state NOT NULL,
  to_state   incident_state NOT NULL,
  PRIMARY KEY (from_state, to_state)
);
-- One tuple per line: tests/test_states.py parses this block to detect drift from Python.
INSERT INTO legal_transitions (from_state, to_state) VALUES
('DETECTED','LOCALIZED'),
('DETECTED','ESCALATED'),
('DETECTED','ABORTED'),
('LOCALIZED','HYPOTHESIZED'),
('LOCALIZED','ESCALATED'),
('LOCALIZED','ABORTED'),
('HYPOTHESIZED','FALSIFYING'),
('HYPOTHESIZED','ESCALATED'),
('HYPOTHESIZED','ABORTED'),
('FALSIFYING','FALSIFYING'),
('FALSIFYING','REPLAYING'),
('FALSIFYING','GATED'),
('FALSIFYING','ESCALATED'),
('FALSIFYING','ABORTED'),
('REPLAYING','FALSIFYING'),
('REPLAYING','GATED'),
('REPLAYING','ESCALATED'),
('REPLAYING','ABORTED'),
('GATED','GATED'),
('GATED','VERIFIED'),
('GATED','ESCALATED'),
('GATED','ABORTED');

-- ------------------------------------------------------------------------ incidents
CREATE TABLE incidents (
  id               uuid PRIMARY KEY,
  fingerprint      text NOT NULL CHECK (length(fingerprint) BETWEEN 8 AND 128),
  state            incident_state NOT NULL DEFAULT 'DETECTED',
  terminal_reason  escalation_reason,
  lease_owner      text,
  lease_epoch      bigint NOT NULL DEFAULT 0 CHECK (lease_epoch >= 0),
  lease_expires_at timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  -- ESCALATED/ABORTED must carry a reason; every other state must not.
  CONSTRAINT reason_iff_escalated_or_aborted
    CHECK ((state IN ('ESCALATED','ABORTED')) = (terminal_reason IS NOT NULL))
);
-- At most one ACTIVE incident per fingerprint: duplicate alerts cannot spawn duplicate runs.
CREATE UNIQUE INDEX one_active_incident_per_fingerprint
  ON incidents (fingerprint) WHERE state NOT IN ('VERIFIED','ESCALATED','ABORTED');

-- --------------------------------------------------------------------- event log
CREATE TABLE incident_events (
  id              bigserial PRIMARY KEY,
  incident_id     uuid NOT NULL REFERENCES incidents(id),
  seq             integer NOT NULL CHECK (seq >= 1),
  kind            event_kind NOT NULL,
  idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 8 AND 128),
  lease_epoch     bigint NOT NULL,
  payload         jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  payload_hash    text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (incident_id, seq),
  UNIQUE (incident_id, idempotency_key)
);

CREATE FUNCTION nw_forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'NW099';
END $$;

CREATE TRIGGER incident_events_append_only
  BEFORE UPDATE OR DELETE ON incident_events FOR EACH ROW EXECUTE FUNCTION nw_forbid_mutation();
CREATE TRIGGER incident_events_no_truncate
  BEFORE TRUNCATE ON incident_events FOR EACH STATEMENT EXECUTE FUNCTION nw_forbid_mutation();

-- ------------------------------------------------------------------------ evidence
CREATE TABLE evidence (
  incident_id  uuid NOT NULL REFERENCES incidents(id),
  evidence_id  text NOT NULL CHECK (evidence_id ~ '^EV-[0-9]{3,5}$'),
  kind         text NOT NULL CHECK (kind IN ('log_template','metric','deploy','trace_edge','probe','replay')),
  payload      jsonb NOT NULL,
  content_hash text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (incident_id, evidence_id)
);
CREATE TRIGGER evidence_append_only
  BEFORE UPDATE OR DELETE ON evidence FOR EACH ROW EXECUTE FUNCTION nw_forbid_mutation();

-- ---------------------------------------------------------------- append function
CREATE FUNCTION nw_append_event(
  p_incident     uuid,
  p_expected_seq integer,
  p_kind         event_kind,
  p_key          text,
  p_epoch        bigint,
  p_payload      jsonb
) RETURNS TABLE (out_seq integer, out_deduplicated boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  inc        incidents%ROWTYPE;
  existing   incident_events%ROWTYPE;
  cur_max    integer;
  new_hash   text;
  v_from     incident_state;
  v_to       incident_state;
  v_reason   escalation_reason;
BEGIN
  SELECT * INTO inc FROM incidents WHERE id = p_incident FOR UPDATE;   -- serialises appenders
  IF NOT FOUND THEN
    RAISE EXCEPTION 'unknown incident' USING ERRCODE = 'NW007';
  END IF;

  IF p_epoch <> inc.lease_epoch THEN
    RAISE EXCEPTION 'stale epoch % (current %)', p_epoch, inc.lease_epoch USING ERRCODE = 'NW001';
  END IF;

  new_hash := encode(sha256(convert_to(p_payload::text, 'UTF8')), 'hex');

  SELECT * INTO existing FROM incident_events
   WHERE incident_id = p_incident AND idempotency_key = p_key;
  IF FOUND THEN
    IF existing.payload_hash = new_hash AND existing.kind = p_kind THEN
      RETURN QUERY SELECT existing.seq, true;      -- idempotent replay after a crash
      RETURN;
    END IF;
    RAISE EXCEPTION 'idempotency key reused with different payload' USING ERRCODE = 'NW003';
  END IF;

  IF inc.state IN ('VERIFIED','ESCALATED','ABORTED') AND p_kind <> 'APPROVAL_GRANTED' THEN
    RAISE EXCEPTION 'incident is terminal (%)', inc.state USING ERRCODE = 'NW006';
  END IF;

  SELECT COALESCE(MAX(e.seq), 0) INTO cur_max FROM incident_events e WHERE e.incident_id = p_incident;
  IF p_expected_seq <> cur_max + 1 THEN
    RAISE EXCEPTION 'expected seq %, next is %', p_expected_seq, cur_max + 1 USING ERRCODE = 'NW002';
  END IF;

  IF p_kind = 'STATE_CHANGED' THEN
    v_from := (p_payload ->> 'from')::incident_state;
    v_to   := (p_payload ->> 'to')::incident_state;
    IF v_from IS DISTINCT FROM inc.state THEN
      RAISE EXCEPTION 'payload.from % but incident is %', v_from, inc.state USING ERRCODE = 'NW004';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM legal_transitions WHERE from_state = v_from AND to_state = v_to) THEN
      RAISE EXCEPTION 'illegal transition % -> %', v_from, v_to USING ERRCODE = 'NW004';
    END IF;
    IF v_to IN ('ESCALATED','ABORTED') THEN
      v_reason := (p_payload ->> 'reason')::escalation_reason;   -- NULL fails the CHECK below
    ELSE
      v_reason := NULL;
    END IF;
    UPDATE incidents SET state = v_to, terminal_reason = v_reason, updated_at = now()
     WHERE id = p_incident;
  END IF;

  INSERT INTO incident_events (incident_id, seq, kind, idempotency_key, lease_epoch, payload, payload_hash)
  VALUES (p_incident, cur_max + 1, p_kind, p_key, p_epoch, p_payload, new_hash);

  RETURN QUERY SELECT cur_max + 1, false;
END $$;

-- ------------------------------------------------------------------------ leases
-- Claim the next non-terminal incident whose lease is free or expired. Epoch is the fencing token.
CREATE FUNCTION nw_claim_next(p_owner text, p_ttl interval)
RETURNS TABLE (out_incident uuid, out_epoch bigint) LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE v_id uuid;
BEGIN
  SELECT i.id INTO v_id FROM incidents i
   WHERE i.state NOT IN ('VERIFIED','ESCALATED','ABORTED')
     AND (i.lease_owner IS NULL OR i.lease_expires_at <= now())
   ORDER BY i.created_at
   FOR UPDATE SKIP LOCKED
   LIMIT 1;
  IF v_id IS NULL THEN RETURN; END IF;
  UPDATE incidents
     SET lease_owner = p_owner, lease_epoch = lease_epoch + 1,
         lease_expires_at = now() + p_ttl, updated_at = now()
   WHERE id = v_id;
  RETURN QUERY SELECT v_id, (SELECT lease_epoch FROM incidents WHERE id = v_id);
END $$;

-- Extend a lease only while we are still the current holder (same owner AND same epoch).
CREATE FUNCTION nw_heartbeat(p_incident uuid, p_owner text, p_epoch bigint, p_ttl interval)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE n integer;
BEGIN
  UPDATE incidents SET lease_expires_at = now() + p_ttl
   WHERE id = p_incident AND lease_owner = p_owner AND lease_epoch = p_epoch
     AND state NOT IN ('VERIFIED','ESCALATED','ABORTED');
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n = 1;
END $$;

-- The three functions above are SECURITY DEFINER: the application role has NO direct INSERT/UPDATE
-- on incident_events or UPDATE on incidents, so these functions are the only write path and the
-- epoch / sequence / transition checks cannot be bypassed by an application bug or SQL injection.
REVOKE ALL ON FUNCTION nw_append_event(uuid, integer, event_kind, text, bigint, jsonb) FROM PUBLIC;
REVOKE ALL ON FUNCTION nw_claim_next(text, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION nw_heartbeat(uuid, text, bigint, interval) FROM PUBLIC;

-- ----------------------------------------------------------------- LLM cache + trace
CREATE TABLE llm_cache (
  request_hash      text PRIMARY KEY,       -- sha256(model, prompt-file hash, canonical prompt)
  model             text NOT NULL,
  response          text NOT NULL,
  prompt_tokens     integer NOT NULL CHECK (prompt_tokens >= 0),
  completion_tokens integer NOT NULL CHECK (completion_tokens >= 0),
  created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE llm_calls (
  id               bigserial PRIMARY KEY,
  incident_id      uuid REFERENCES incidents(id),
  step             text NOT NULL,
  model            text NOT NULL,
  request_hash     text NOT NULL,
  prompt_file_hash text NOT NULL,
  outcome          text NOT NULL CHECK (outcome IN
    ('ok','timeout','rate_limited','malformed_json','schema_violation','unknown_reference','provider_error','cache_hit')),
  attempt          integer NOT NULL CHECK (attempt BETWEEN 1 AND 5),
  latency_ms       integer NOT NULL CHECK (latency_ms >= 0),
  prompt_tokens    integer NOT NULL DEFAULT 0,
  completion_tokens integer NOT NULL DEFAULT 0,
  created_at       timestamptz NOT NULL DEFAULT now()
);

-- ------------------------------------------------- observed system data (ingest side)
CREATE TABLE log_templates (
  id          serial PRIMARY KEY,
  skeleton    text NOT NULL UNIQUE,
  quarantined boolean NOT NULL DEFAULT false
);

CREATE TABLE log_events (
  id          bigserial PRIMARY KEY,
  ts          timestamptz NOT NULL,
  service     text NOT NULL,
  level       text NOT NULL CHECK (level IN ('DEBUG','INFO','WARNING','ERROR')),
  trace_id    text,
  span_id     text,
  parent_id   text,
  template_id integer REFERENCES log_templates(id),
  raw_message text NOT NULL            -- untrusted; NOT visible to the probe role
);
CREATE INDEX log_events_service_ts ON log_events (service, ts);
CREATE INDEX log_events_template_ts ON log_events (template_id, ts);

CREATE TABLE deploys (
  change_id   text PRIMARY KEY CHECK (change_id ~ '^c-[a-z0-9]{3,16}$'),
  service     text NOT NULL,
  kind        text NOT NULL CHECK (kind IN ('deploy','config')),
  ts          timestamptz NOT NULL,
  description text NOT NULL CHECK (length(description) <= 200)
);

-- Probe role sees structured columns only: never raw_message, never free text from users.
CREATE VIEW v_log_events AS
  SELECT ts, service, level, trace_id, span_id, parent_id, template_id FROM log_events;
CREATE VIEW v_deploys AS
  SELECT change_id, service, kind, ts FROM deploys;

-- Role creation needs a superuser + password, so deploy/00_roles.sh does it. Grants are
-- conditional so this file also applies cleanly where the role does not exist.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nw_probe') THEN
    ALTER ROLE nw_probe SET default_transaction_read_only = on;
    ALTER ROLE nw_probe SET statement_timeout = '2s';
    ALTER ROLE nw_probe SET idle_in_transaction_session_timeout = '5s';
    GRANT SELECT ON v_log_events, v_deploys TO nw_probe;
  END IF;
END $$;
