-- Master spec: sanctioned write paths, immutability, roles. Applied after 010_master_ctl.sql.
-- Principle: application roles hold no direct write privilege on ctl.* ; every transition is a SECURITY DEFINER function.
BEGIN;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nw_agent')  THEN CREATE ROLE nw_agent;  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nw_runner') THEN CREATE ROLE nw_runner; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nw_shop')   THEN CREATE ROLE nw_shop;   END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nw_reader') THEN CREATE ROLE nw_reader; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='nw_probe2') THEN CREATE ROLE nw_probe2; END IF;
END $$;

-- ---------- immutability ----------
CREATE FUNCTION ctl.no_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'table %.% is append-only', TG_TABLE_SCHEMA, TG_TABLE_NAME USING ERRCODE='NW403'; END $$;

DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['ctl.event','ctl.hypothesis','ctl.prediction','ctl.observation','ctl.assessment',
                           'ctl.manifest','ctl.receipt','ctl.protocol','shop.charge','shop.shop_order','eval.offer','obs.span'] LOOP
    EXECUTE format('CREATE TRIGGER %I BEFORE UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION ctl.no_mutation()',
                   'immut_'||replace(t,'.','_'), t);
    EXECUTE format('CREATE TRIGGER %I BEFORE TRUNCATE ON %s FOR EACH STATEMENT EXECUTE FUNCTION ctl.no_mutation()',
                   'trunc_'||replace(t,'.','_'), t);
  END LOOP;
END $$;

-- ---------- phase machine ----------
CREATE FUNCTION ctl.legal_step(a ctl.phase, b ctl.phase) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
  SELECT (a,b) IN (
    ('DETECTED','LOCALIZED'),('LOCALIZED','INVESTIGATING'),('INVESTIGATING','REPLAY_PENDING'),
    ('REPLAY_PENDING','REPLAYING'),('REPLAYING','ASSESSING'),
    ('INVESTIGATING','ESCALATED'),('LOCALIZED','ESCALATED'),('DETECTED','ESCALATED'),('REPLAY_PENDING','ESCALATED'),
    ('DETECTED','ABORTED'),('LOCALIZED','ABORTED'),('INVESTIGATING','ABORTED'),
    ('REPLAY_PENDING','ABORTED'),('REPLAYING','ABORTED'),('ASSESSING','ABORTED'))
$$;

CREATE FUNCTION ctl.is_terminal(p ctl.phase) RETURNS boolean LANGUAGE sql IMMUTABLE AS $$
  SELECT p IN ('VERIFIED_REPLAY','REFUSED','INCONCLUSIVE','ESCALATED','ABORTED') $$;

-- ---------- incidents, leases, events ----------
CREATE FUNCTION ctl.open_incident(p_scope uuid, p_protocol ctl.digest, p_deadline timestamptz, p_projection ctl.doc DEFAULT '{}')
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE v uuid := gen_random_uuid();
BEGIN
  INSERT INTO ctl.incident(id,scope,protocol,created,deadline,phase,projection)
  VALUES (v,p_scope,p_protocol,now(),p_deadline,'DETECTED',p_projection);
  RETURN v;
EXCEPTION WHEN unique_violation THEN
  RAISE EXCEPTION 'an incident is already active' USING ERRCODE='NW409';
END $$;

CREATE FUNCTION ctl.claim(p_incident uuid, p_worker uuid, p_lease interval)
RETURNS ctl.nn LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r ctl.incident%ROWTYPE;
BEGIN
  SELECT * INTO r FROM ctl.incident WHERE id=p_incident FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such incident' USING ERRCODE='NW404'; END IF;
  IF ctl.is_terminal(r.phase) THEN RAISE EXCEPTION 'incident is terminal' USING ERRCODE='NW409'; END IF;
  IF r.owner IS NOT NULL AND r.owner<>p_worker AND r.lease_until>now() THEN
    RAISE EXCEPTION 'lease held by another worker' USING ERRCODE='NW409'; END IF;
  UPDATE ctl.incident SET owner=p_worker, lease_until=now()+p_lease,
         epoch = CASE WHEN owner IS NOT DISTINCT FROM p_worker AND lease_until>now() THEN epoch ELSE epoch+1 END
   WHERE id=p_incident RETURNING epoch INTO r.epoch;
  RETURN r.epoch;
END $$;

-- internal: verifies the caller still owns the incident at this epoch.
CREATE FUNCTION ctl.assert_owner(p_incident uuid, p_epoch ctl.nn) RETURNS ctl.incident LANGUAGE plpgsql
SET search_path=pg_catalog,pg_temp AS $$
DECLARE r ctl.incident%ROWTYPE;
BEGIN
  SELECT * INTO r FROM ctl.incident WHERE id=p_incident FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such incident' USING ERRCODE='NW404'; END IF;
  IF ctl.is_terminal(r.phase) THEN RAISE EXCEPTION 'incident is terminal' USING ERRCODE='NW409'; END IF;
  IF r.epoch<>p_epoch OR r.owner IS NULL OR r.lease_until<=now() THEN
    RAISE EXCEPTION 'stale or expired lease (epoch %, held %)', p_epoch, r.epoch USING ERRCODE='NW409'; END IF;
  RETURN r;
END $$;

CREATE FUNCTION ctl.append_event(p_incident uuid, p_epoch ctl.nn, p_producer uuid, p_step text, p_kind text, p_body ctl.doc)
RETURNS ctl.nn LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r ctl.incident; prev text; h text; ex ctl.event%ROWTYPE; s ctl.nn;
BEGIN
  r := ctl.assert_owner(p_incident,p_epoch);
  SELECT hash INTO prev FROM ctl.event WHERE incident=p_incident ORDER BY seq DESC LIMIT 1;
  s := r.seq+1;
  h := encode(sha256(convert_to(coalesce(prev,repeat('0',64))||'|'||p_incident||'|'||s||'|'||p_kind||'|'||p_step||'|'||p_body::text,'UTF8')),'hex');
  SELECT * INTO ex FROM ctl.event WHERE incident=p_incident AND producer_op=p_producer AND step=p_step;
  IF FOUND THEN
    IF ex.kind=p_kind AND ex.body=p_body THEN RETURN ex.seq; END IF;
    RAISE EXCEPTION 'step % already recorded with different content', p_step USING ERRCODE='NW409';
  END IF;
  INSERT INTO ctl.event(incident,seq,event_id,producer_op,step,kind,at,body,hash)
  VALUES (p_incident,s,gen_random_uuid(),p_producer,p_step,p_kind,now(),p_body,h);
  UPDATE ctl.incident SET seq=s WHERE id=p_incident;
  RETURN s;
END $$;

CREATE FUNCTION ctl.advance(p_incident uuid, p_epoch ctl.nn, p_to ctl.phase)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r ctl.incident;
BEGIN
  r := ctl.assert_owner(p_incident,p_epoch);
  IF p_to IN ('VERIFIED_REPLAY','REFUSED','INCONCLUSIVE') THEN
    RAISE EXCEPTION 'verdict phases are written only by ctl.decide' USING ERRCODE='NW403'; END IF;
  IF NOT ctl.legal_step(r.phase,p_to) THEN
    RAISE EXCEPTION 'illegal transition % -> %', r.phase, p_to USING ERRCODE='NW409'; END IF;
  IF ctl.is_terminal(p_to) THEN
    UPDATE ctl.incident SET phase=p_to, owner=NULL, lease_until=NULL WHERE id=p_incident;
  ELSE
    UPDATE ctl.incident SET phase=p_to WHERE id=p_incident;
  END IF;
END $$;

-- ---------- dispatch slots: reserved BEFORE the call, never reused ----------
CREATE FUNCTION ctl.reserve_dispatch(p_incident uuid, p_epoch ctl.nn, p_kind text, p_request ctl.digest)
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE cap int := CASE p_kind WHEN 'MODEL' THEN 4 WHEN 'PROBE' THEN 8 ELSE NULL END; n int; ex int;
BEGIN
  IF cap IS NULL THEN RAISE EXCEPTION 'unknown dispatch kind' USING ERRCODE='NW400'; END IF;
  PERFORM ctl.assert_owner(p_incident,p_epoch);
  SELECT slot INTO ex FROM ctl.dispatch WHERE incident=p_incident AND kind=p_kind AND request_hash=p_request;
  IF FOUND THEN RETURN ex; END IF;
  SELECT coalesce(max(slot),0)+1 INTO n FROM ctl.dispatch WHERE incident=p_incident AND kind=p_kind;
  IF n>cap THEN RAISE EXCEPTION 'dispatch budget exhausted for %', p_kind USING ERRCODE='NW429'; END IF;
  INSERT INTO ctl.dispatch(incident,kind,slot,epoch,request_hash,status) VALUES (p_incident,p_kind,n,p_epoch,p_request,'RESERVED');
  RETURN n;
END $$;

CREATE FUNCTION ctl.settle_dispatch(p_incident uuid, p_epoch ctl.nn, p_kind text, p_slot int, p_status text, p_usage ctl.doc)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
  PERFORM ctl.assert_owner(p_incident,p_epoch);
  IF p_status NOT IN ('RETURNED','UNKNOWN') THEN RAISE EXCEPTION 'bad status' USING ERRCODE='NW400'; END IF;
  UPDATE ctl.dispatch SET status=p_status, usage=p_usage
   WHERE incident=p_incident AND kind=p_kind AND slot=p_slot AND status='RESERVED';
  IF NOT FOUND THEN RAISE EXCEPTION 'slot not reserved' USING ERRCODE='NW409'; END IF;
END $$;

-- ---------- registration before observation (anti post-hoc) ----------
CREATE FUNCTION ctl.register_hypothesis(p_incident uuid, p_epoch ctl.nn, p_producer uuid, p_step text,
                                        p_id uuid, p_rev int, p_subject text, p_category text, p_claim text)
RETURNS ctl.nn LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE s ctl.nn;
BEGIN
  s := ctl.append_event(p_incident,p_epoch,p_producer,p_step,'HYPOTHESIS',
        jsonb_build_object('id',p_id,'rev',p_rev,'subject',p_subject,'category',p_category,'claim',p_claim));
  INSERT INTO ctl.hypothesis(incident,id,rev,subject,category,claim,reg_seq)
  VALUES (p_incident,p_id,p_rev,p_subject,p_category,p_claim,s) ON CONFLICT DO NOTHING;
  RETURN s;
END $$;

CREATE FUNCTION ctl.register_prediction(p_incident uuid, p_epoch ctl.nn, p_producer uuid, p_step text,
                                        p_id uuid, p_hyp uuid, p_rev int, p_key ctl.digest, p_rule text,
                                        p_expected ctl.doc, p_cutoff timestamptz)
RETURNS ctl.nn LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE s ctl.nn;
BEGIN
  s := ctl.append_event(p_incident,p_epoch,p_producer,p_step,'PREDICTION',
        jsonb_build_object('id',p_id,'hyp',p_hyp,'rev',p_rev,'key',p_key,'rule',p_rule,'expected',p_expected));
  INSERT INTO ctl.prediction(incident,id,hyp,rev,key,rule,expected,reg_seq,cutoff)
  VALUES (p_incident,p_id,p_hyp,p_rev,p_key,p_rule,p_expected,s,p_cutoff) ON CONFLICT DO NOTHING;
  RETURN s;
END $$;

CREATE FUNCTION ctl.record_observation(p_incident uuid, p_epoch ctl.nn, p_producer uuid, p_step text,
        p_key ctl.digest, p_attempt int, p_source ctl.digest, p_lineage ctl.digest,
        p_from timestamptz, p_to timestamptz, p_watermark text, p_data ctl.doc, p_quality ctl.doc)
RETURNS ctl.nn LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE s ctl.nn;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM ctl.prediction WHERE incident=p_incident AND key=p_key) THEN
    RAISE EXCEPTION 'no registered prediction for measurement key (post-hoc evidence refused)' USING ERRCODE='NW422'; END IF;
  s := ctl.append_event(p_incident,p_epoch,p_producer,p_step,'OBSERVATION',
        jsonb_build_object('key',p_key,'attempt',p_attempt,'source',p_source,'lineage',p_lineage,'data',p_data));
  IF EXISTS (SELECT 1 FROM ctl.prediction WHERE incident=p_incident AND key=p_key AND reg_seq>=s) THEN
    RAISE EXCEPTION 'observation does not follow its prediction registration' USING ERRCODE='NW422'; END IF;
  INSERT INTO ctl.observation(incident,key,attempt,seq,source,lineage,from_at,to_at,watermark,data,quality)
  VALUES (p_incident,p_key,p_attempt,s,p_source,p_lineage,p_from,p_to,p_watermark,p_data,p_quality) ON CONFLICT DO NOTHING;
  RETURN s;
END $$;

-- ---------- run seal (shop) ----------
CREATE FUNCTION shop.open_run(p_run uuid) RETURNS void LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
  INSERT INTO shop.run_guard(run,state) VALUES (p_run,'OPEN') ON CONFLICT DO NOTHING $$;

-- Exclusive lock: waits for in-flight shared-lock writers, then no later write can enter.
CREATE FUNCTION shop.seal_run(p_run uuid) RETURNS timestamptz LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE g shop.run_guard%ROWTYPE;
BEGIN
  SELECT * INTO g FROM shop.run_guard WHERE run=p_run FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'unknown run' USING ERRCODE='NW404'; END IF;
  IF g.state='SEALED' THEN RETURN g.sealed_at; END IF;
  UPDATE shop.run_guard SET state='SEALED', sealed_at=clock_timestamp() WHERE run=p_run RETURNING sealed_at INTO g.sealed_at;
  RETURN g.sealed_at;
END $$;

CREATE FUNCTION shop.begin_checkout(p_run uuid, p_req uuid, p_basket jsonb, p_amount ctl.nn, p_currency text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE g shop.run_guard%ROWTYPE; ph ctl.digest; ex shop.intent%ROWTYPE;
BEGIN
  SELECT * INTO g FROM shop.run_guard WHERE run=p_run FOR SHARE;
  IF NOT FOUND OR g.state<>'OPEN' THEN RAISE EXCEPTION 'run is sealed' USING ERRCODE='NW423'; END IF;
  ph := encode(sha256(convert_to(p_basket::text||'|'||p_amount||'|'||p_currency,'UTF8')),'hex');
  SELECT * INTO ex FROM shop.intent WHERE run=p_run AND req=p_req;
  IF FOUND THEN
    IF ex.payload=ph THEN RETURN ex.state; END IF;
    RAISE EXCEPTION 'request_id reused with a changed payload' USING ERRCODE='NW409';
  END IF;
  INSERT INTO shop.intent(run,req,payload,basket,amount,currency,state,created)
  VALUES (p_run,p_req,ph,p_basket,p_amount,p_currency,'PENDING',now());
  RETURN 'PENDING';
END $$;

-- The service reports what it actually ordered and charged. The database does NOT cross-check them:
-- that is the independent ledger's job (a verifier that trusted the release's own books proves nothing).
CREATE FUNCTION shop.commit_checkout(p_run uuid, p_req uuid, p_order_amount ctl.nn, p_charge_amount ctl.nn)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE g shop.run_guard%ROWTYPE; i shop.intent%ROWTYPE;
BEGIN
  SELECT * INTO g FROM shop.run_guard WHERE run=p_run FOR SHARE;
  IF NOT FOUND OR g.state<>'OPEN' THEN RAISE EXCEPTION 'run is sealed' USING ERRCODE='NW423'; END IF;
  SELECT * INTO i FROM shop.intent WHERE run=p_run AND req=p_req FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such intent' USING ERRCODE='NW404'; END IF;
  IF i.state='COMMITTED' THEN RETURN; END IF;
  IF i.state<>'PENDING' THEN RAISE EXCEPTION 'intent not pending' USING ERRCODE='NW409'; END IF;
  INSERT INTO shop.shop_order(run,req,id,amount,currency,at) VALUES (p_run,p_req,gen_random_uuid(),p_order_amount,i.currency,now());
  INSERT INTO shop.charge(run,req,id,amount,currency,at)     VALUES (p_run,p_req,gen_random_uuid(),p_charge_amount,i.currency,now());
  UPDATE shop.intent SET state='COMMITTED' WHERE run=p_run AND req=p_req;
END $$;

CREATE FUNCTION shop.reject_checkout(p_run uuid, p_req uuid) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE g shop.run_guard%ROWTYPE;
BEGIN
  SELECT * INTO g FROM shop.run_guard WHERE run=p_run FOR SHARE;
  IF NOT FOUND OR g.state<>'OPEN' THEN RAISE EXCEPTION 'run is sealed' USING ERRCODE='NW423'; END IF;
  UPDATE shop.intent SET state='REJECTED' WHERE run=p_run AND req=p_req AND state='PENDING';
END $$;

-- ---------- manifests (producer-only) ----------
CREATE FUNCTION ctl.write_manifest(p_run uuid, p_kind text, p_producer text, p_protocol ctl.digest, p_payload ctl.doc)
RETURNS ctl.digest LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a ctl.arm%ROWTYPE; d ctl.digest; want text;
BEGIN
  want := CASE p_kind WHEN 'WORKLOAD' THEN 'controller' WHEN 'DRIVER' THEN 'driver' WHEN 'LEDGER' THEN 'ledger' WHEN 'TELEMETRY' THEN 'telemetry' END;
  IF want IS NULL OR want<>p_producer THEN RAISE EXCEPTION 'producer % may not write % manifests', p_producer, p_kind USING ERRCODE='NW403'; END IF;
  SELECT * INTO a FROM ctl.arm WHERE run=p_run FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'unknown run' USING ERRCODE='NW404'; END IF;
  IF a.state IN ('CLOSED','FAILED') THEN RAISE EXCEPTION 'arm is closed' USING ERRCODE='NW423'; END IF;
  IF p_kind='LEDGER' AND NOT EXISTS (SELECT 1 FROM shop.run_guard WHERE run=p_run AND state='SEALED') THEN
    RAISE EXCEPTION 'ledger manifest requires a sealed run' USING ERRCODE='NW423'; END IF;
  d := encode(sha256(convert_to(p_payload::text,'UTF8')),'hex');
  INSERT INTO ctl.manifest(run,kind,attempt,protocol,bytes,digest,producer,payload)
  VALUES (p_run,p_kind,a.attempt,p_protocol,octet_length(p_payload::text),d,p_producer,p_payload);
  RETURN d;
EXCEPTION WHEN unique_violation THEN
  RAISE EXCEPTION '% manifest already written for run', p_kind USING ERRCODE='NW409';
END $$;

-- ---------- the single terminal decision ----------
CREATE FUNCTION ctl.decide(p_incident uuid, p_epoch ctl.nn, p_decision ctl.phase, p_reason text, p_evidence ctl.doc, p_ttl interval)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r ctl.incident; e ctl.experiment%ROWTYPE; n int; rid uuid := gen_random_uuid(); d ctl.digest;
BEGIN
  r := ctl.assert_owner(p_incident,p_epoch);
  IF p_decision NOT IN ('VERIFIED_REPLAY','REFUSED','INCONCLUSIVE') THEN RAISE EXCEPTION 'not a verdict' USING ERRCODE='NW400'; END IF;
  IF r.phase<>'ASSESSING' THEN RAISE EXCEPTION 'decide requires ASSESSING, not %', r.phase USING ERRCODE='NW409'; END IF;
  SELECT * INTO e FROM ctl.experiment WHERE incident=p_incident;
  IF NOT FOUND THEN RAISE EXCEPTION 'no experiment' USING ERRCODE='NW409'; END IF;
  SELECT count(*) INTO n FROM ctl.manifest m JOIN ctl.arm a ON a.run=m.run WHERE a.exp=e.id;
  IF p_decision='VERIFIED_REPLAY' AND n<>12 THEN
    RAISE EXCEPTION 'VERIFIED_REPLAY requires 12 sealed manifests, found %', n USING ERRCODE='NW422'; END IF;
  IF p_decision='VERIFIED_REPLAY' AND EXISTS (SELECT 1 FROM ctl.arm WHERE exp=e.id AND state<>'CLOSED') THEN
    RAISE EXCEPTION 'every arm must be CLOSED' USING ERRCODE='NW422'; END IF;
  d := encode(sha256(convert_to(p_incident||'|'||p_decision||'|'||p_reason||'|'||p_evidence::text,'UTF8')),'hex');
  INSERT INTO ctl.receipt(id,incident,digest,decision,reason,evidence,issued,expires)
  VALUES (rid,p_incident,d,p_decision,p_reason,p_evidence,now(),now()+p_ttl);
  UPDATE ctl.incident SET phase=p_decision, owner=NULL, lease_until=NULL WHERE id=p_incident;
  RETURN rid;
END $$;

-- ---------- grants ----------
REVOKE ALL ON SCHEMA ctl, shop, eval, obs FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA ctl, shop, eval, obs FROM PUBLIC;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA ctl, shop, eval, obs FROM PUBLIC;
GRANT USAGE ON SCHEMA ctl, shop, eval, obs TO nw_agent, nw_runner, nw_shop, nw_reader, nw_probe2;

GRANT EXECUTE ON FUNCTION ctl.open_incident, ctl.claim, ctl.append_event, ctl.advance, ctl.reserve_dispatch, ctl.settle_dispatch,
  ctl.register_hypothesis, ctl.register_prediction, ctl.record_observation, ctl.decide TO nw_agent;
GRANT EXECUTE ON FUNCTION shop.open_run, shop.seal_run, ctl.write_manifest TO nw_runner;
GRANT EXECUTE ON FUNCTION shop.begin_checkout, shop.commit_checkout, shop.reject_checkout TO nw_shop;

-- read-only dashboards/API: the whole ctl surface except sessions
GRANT SELECT ON ctl.incident, ctl.event, ctl.dispatch, ctl.hypothesis, ctl.prediction, ctl.observation, ctl.assessment,
  ctl.experiment, ctl.arm, ctl.manifest, ctl.receipt, ctl.protocol, ctl.release, ctl.target TO nw_reader;
-- the runner reads the ledger tables to build the LEDGER manifest; the shop service reads only its own intents
GRANT SELECT ON shop.intent, shop.charge, shop.shop_order, shop.run_guard, eval.offer, eval.attempt TO nw_runner;
GRANT INSERT ON eval.offer, eval.attempt TO nw_runner;
GRANT SELECT ON shop.intent TO nw_shop;
-- probe: telemetry only
GRANT SELECT ON obs.span TO nw_probe2;
GRANT INSERT ON obs.span TO nw_runner;
COMMIT;
