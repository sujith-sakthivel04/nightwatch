-- Remediation executor: hash-bound operator approval, durable start boundary, compare-and-swap apply, fail-closed quarantine.
-- Separation of duty: the agent investigates and verifies (nw_agent), a human operator approves (nw_operator), a separate
-- executor role applies (nw_executor). No role can do two of the three. Every write goes through a function below.
BEGIN;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nw_operator') THEN CREATE ROLE nw_operator; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nw_executor') THEN CREATE ROLE nw_executor; END IF;
END $$;

ALTER TABLE ctl.action ADD COLUMN prev_image ctl.digest, ADD COLUMN prev_config ctl.digest, ADD COLUMN finished timestamptz;

-- Originally: (status IN (running states)) = (started IS NOT NULL). That forbids a started action ending as INVALIDATED
-- (an attempt that was reverted). Relax it to one direction: a running state always has a start time.
DO $$ DECLARE c text; BEGIN
  FOR c IN SELECT conname FROM pg_constraint
            WHERE conrelid='ctl.action'::regclass AND contype='c' AND pg_get_constraintdef(oid) LIKE '%started IS NOT NULL%' LOOP
    EXECUTE format('ALTER TABLE ctl.action DROP CONSTRAINT %I', c);
  END LOOP;
END $$;
ALTER TABLE ctl.action ADD CONSTRAINT action_started_when_running
  CHECK (status NOT IN ('STARTED','APPLIED','QUARANTINED') OR started IS NOT NULL);

-- ---------- operator: approve a VERIFIED_REPLAY receipt (bound to its digest) ----------
CREATE FUNCTION ctl.approve_action(p_op uuid, p_scope uuid, p_key uuid, p_incident uuid, p_receipt uuid, p_digest ctl.digest, p_ttl interval)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE pr ctl.principal_scope%ROWTYPE; inc ctl.incident%ROWTYPE; rc ctl.receipt%ROWTYPE; ex ctl.experiment%ROWTYPE;
        t ctl.target%ROWTYPE; prior ctl.command%ROWTYPE; intent ctl.digest; aid uuid := gen_random_uuid();
BEGIN
  SELECT * INTO pr FROM ctl.principal_scope WHERE op=p_op AND scope=p_scope;
  IF NOT FOUND OR pr.role<>'operator' THEN RAISE EXCEPTION 'not an operator for this scope' USING ERRCODE='NW403'; END IF;
  intent := encode(sha256(convert_to('approve|'||p_incident||'|'||p_receipt||'|'||p_digest,'UTF8')),'hex');
  SELECT * INTO prior FROM ctl.command WHERE op=p_op AND scope=p_scope AND key=p_key;
  IF FOUND THEN
    IF prior.intent<>intent THEN RAISE EXCEPTION 'idempotency key reused with a different intent' USING ERRCODE='NW409'; END IF;
    RETURN (prior.result->>'action')::uuid;
  END IF;
  SELECT * INTO inc FROM ctl.incident WHERE id=p_incident AND scope=p_scope;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such incident in this scope' USING ERRCODE='NW404'; END IF;
  SELECT * INTO rc FROM ctl.receipt WHERE id=p_receipt AND incident=p_incident;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such receipt for this incident' USING ERRCODE='NW404'; END IF;
  IF rc.digest<>p_digest THEN RAISE EXCEPTION 'approval digest does not match the receipt' USING ERRCODE='NW422'; END IF;
  IF rc.decision<>'VERIFIED_REPLAY' THEN RAISE EXCEPTION 'only a VERIFIED_REPLAY receipt can be approved, not %', rc.decision USING ERRCODE='NW422'; END IF;
  IF now()>=rc.expires THEN RAISE EXCEPTION 'receipt expired' USING ERRCODE='NW409'; END IF;
  SELECT * INTO ex FROM ctl.experiment WHERE incident=p_incident;
  SELECT * INTO t FROM ctl.target WHERE service=ex.service FOR UPDATE;
  IF t.state<>'READY' OR t.incarnation<>ex.incarnation OR t.generation<>ex.base_gen OR t.image<>ex.img0 OR t.config<>ex.cfg0 THEN
    RAISE EXCEPTION 'stale receipt: the target is not in the state this experiment verified against' USING ERRCODE='NW409'; END IF;
  IF NOT EXISTS (SELECT 1 FROM ctl.release WHERE service=ex.service AND image=ex.img1 AND config=ex.cfg1 AND eligible) THEN
    RAISE EXCEPTION 'candidate release is no longer eligible' USING ERRCODE='NW422'; END IF;
  INSERT INTO ctl.action(id,incident,receipt,service,incarnation,expected_gen,approved_by,scope,status,expires,prev_image,prev_config)
  VALUES (aid,p_incident,p_receipt,ex.service,t.incarnation,t.generation,p_op,p_scope,'AUTHORIZED',least(now()+p_ttl,rc.expires),t.image,t.config);
  INSERT INTO ctl.command(op,scope,key,incident,verb,intent,result,created)
  VALUES (p_op,p_scope,p_key,p_incident,'approve',intent,jsonb_build_object('action',aid),now());
  RETURN aid;
EXCEPTION WHEN unique_violation THEN
  RAISE EXCEPTION 'an action is already approved for this receipt or active on this service' USING ERRCODE='NW409';
END $$;

-- ---------- operator: revoke before the executor has started ----------
CREATE FUNCTION ctl.revoke_action(p_op uuid, p_scope uuid, p_key uuid, p_action uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE pr ctl.principal_scope%ROWTYPE; a ctl.action%ROWTYPE; prior ctl.command%ROWTYPE; intent ctl.digest;
BEGIN
  SELECT * INTO pr FROM ctl.principal_scope WHERE op=p_op AND scope=p_scope;
  IF NOT FOUND OR pr.role<>'operator' THEN RAISE EXCEPTION 'not an operator for this scope' USING ERRCODE='NW403'; END IF;
  intent := encode(sha256(convert_to('revoke|'||p_action,'UTF8')),'hex');
  SELECT * INTO prior FROM ctl.command WHERE op=p_op AND scope=p_scope AND key=p_key;
  IF FOUND THEN
    IF prior.intent<>intent THEN RAISE EXCEPTION 'idempotency key reused with a different intent' USING ERRCODE='NW409'; END IF;
    RETURN;
  END IF;
  SELECT * INTO a FROM ctl.action WHERE id=p_action AND scope=p_scope FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such action in this scope' USING ERRCODE='NW404'; END IF;
  IF a.status<>'AUTHORIZED' THEN RAISE EXCEPTION 'cannot revoke: action is already %', a.status USING ERRCODE='NW409'; END IF;
  UPDATE ctl.action SET status='REVOKED', finished=now() WHERE id=p_action;
  INSERT INTO ctl.command(op,scope,key,incident,verb,intent,result,created)
  VALUES (p_op,p_scope,p_key,a.incident,'revoke',intent,jsonb_build_object('action',p_action),now());
END $$;

-- ---------- executor: the durable start boundary ----------
-- Returns the release to deploy, or no rows when the action expired or went stale (the new status is persisted either way).
CREATE FUNCTION ctl.start_action(p_action uuid, p_max_per_hour int)
RETURNS TABLE(out_service text, out_image ctl.digest, out_config ctl.digest, out_prev_image ctl.digest, out_prev_config ctl.digest, out_gen ctl.nn)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a ctl.action%ROWTYPE; t ctl.target%ROWTYPE; ex ctl.experiment%ROWTYPE; n int;
BEGIN
  SELECT * INTO a FROM ctl.action WHERE id=p_action FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such action' USING ERRCODE='NW404'; END IF;
  IF a.status<>'AUTHORIZED' THEN RAISE EXCEPTION 'action is %, not AUTHORIZED', a.status USING ERRCODE='NW409'; END IF;
  IF now()>=a.expires THEN
    UPDATE ctl.action SET status='EXPIRED', finished=now() WHERE id=a.id;
    RETURN;
  END IF;
  SELECT * INTO t FROM ctl.target WHERE service=a.service FOR UPDATE;
  IF t.state<>'READY' OR t.incarnation<>a.incarnation OR t.generation<>a.expected_gen OR t.image<>a.prev_image OR t.config<>a.prev_config THEN
    UPDATE ctl.action SET status='INVALIDATED', finished=now() WHERE id=a.id;
    RETURN;
  END IF;
  SELECT count(*) INTO n FROM ctl.action x WHERE x.service=a.service AND x.started > now()-interval '1 hour' AND x.id<>a.id;
  IF n >= p_max_per_hour THEN
    RAISE EXCEPTION 'rate limit: % action(s) already started on % in the last hour', n, a.service USING ERRCODE='NW429'; END IF;
  SELECT * INTO ex FROM ctl.experiment WHERE incident=a.incident;
  UPDATE ctl.action SET status='STARTED', started=now() WHERE id=a.id;
  RETURN QUERY SELECT a.service, ex.img1, ex.cfg1, a.prev_image, a.prev_config, t.generation;
END $$;

-- ---------- executor: record the outcome; the target moves only here, and only by compare-and-swap ----------
-- p_outcome: APPLIED (runtime healthy on the candidate) | REVERTED (candidate unhealthy, previous release proven back) | QUARANTINED
CREATE FUNCTION ctl.finish_action(p_action uuid, p_outcome text, p_observed ctl.doc) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a ctl.action%ROWTYPE; t ctl.target%ROWTYPE; ex ctl.experiment%ROWTYPE; final ctl.action_state; obs jsonb := p_observed; oc text := p_outcome;
BEGIN
  IF oc NOT IN ('APPLIED','REVERTED','QUARANTINED') THEN RAISE EXCEPTION 'bad outcome %', oc USING ERRCODE='NW400'; END IF;
  SELECT * INTO a FROM ctl.action WHERE id=p_action FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such action' USING ERRCODE='NW404'; END IF;
  IF a.status<>'STARTED' THEN RAISE EXCEPTION 'action is %, not STARTED', a.status USING ERRCODE='NW409'; END IF;
  SELECT * INTO t FROM ctl.target WHERE service=a.service FOR UPDATE;
  SELECT * INTO ex FROM ctl.experiment WHERE incident=a.incident;
  IF oc='APPLIED' THEN
    IF t.incarnation<>a.incarnation OR t.generation<>a.expected_gen OR t.state<>'READY' THEN
      oc := 'QUARANTINED';   -- the target moved while we were applying: never record a success we cannot vouch for
      obs := obs || jsonb_build_object('reason','target changed during apply');
    ELSE
      UPDATE ctl.target SET image=ex.img1, config=ex.cfg1, generation=generation+1 WHERE service=a.service;
    END IF;
  END IF;
  IF oc='APPLIED' THEN final := 'APPLIED';
  ELSIF oc='REVERTED' THEN final := 'INVALIDATED';
  ELSE
    final := 'QUARANTINED';
    UPDATE ctl.target SET state='QUARANTINED' WHERE service=a.service;   -- fail closed: no new replay or approval until a human resolves it
  END IF;
  UPDATE ctl.action SET status=final, observed=obs, finished=now() WHERE id=a.id;
  RETURN final::text;
END $$;

-- ---------- operator: lift a quarantine after checking the runtime by hand ----------
CREATE FUNCTION ctl.resolve_quarantine(p_op uuid, p_scope uuid, p_action uuid, p_note text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE pr ctl.principal_scope%ROWTYPE; a ctl.action%ROWTYPE;
BEGIN
  SELECT * INTO pr FROM ctl.principal_scope WHERE op=p_op AND scope=p_scope;
  IF NOT FOUND OR pr.role<>'operator' THEN RAISE EXCEPTION 'not an operator for this scope' USING ERRCODE='NW403'; END IF;
  SELECT * INTO a FROM ctl.action WHERE id=p_action AND scope=p_scope FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such action in this scope' USING ERRCODE='NW404'; END IF;
  IF a.status<>'QUARANTINED' THEN RAISE EXCEPTION 'action is %, not QUARANTINED', a.status USING ERRCODE='NW409'; END IF;
  UPDATE ctl.target SET state='READY' WHERE service=a.service;
  UPDATE ctl.action SET status='INVALIDATED', finished=now(),
         observed=coalesce(observed,'{}'::jsonb) || jsonb_build_object('resolved_by',p_op,'note',left(p_note,200)) WHERE id=a.id;
END $$;

REVOKE EXECUTE ON FUNCTION ctl.approve_action, ctl.revoke_action, ctl.start_action, ctl.finish_action, ctl.resolve_quarantine FROM PUBLIC;
GRANT USAGE ON SCHEMA ctl TO nw_operator, nw_executor;
GRANT EXECUTE ON FUNCTION ctl.approve_action, ctl.revoke_action, ctl.resolve_quarantine TO nw_operator;
GRANT EXECUTE ON FUNCTION ctl.start_action, ctl.finish_action TO nw_executor;
GRANT SELECT ON ctl.incident, ctl.receipt, ctl.experiment, ctl.target, ctl.action TO nw_operator;
GRANT SELECT ON ctl.receipt, ctl.experiment, ctl.target, ctl.action TO nw_executor;
GRANT SELECT ON ctl.action TO nw_reader;
COMMIT;
