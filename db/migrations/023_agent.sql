-- Agent support: span attributes, deploy history, assessments, child incidents, read-only probe role settings.
BEGIN;
ALTER TABLE obs.span ADD COLUMN attrs jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(attrs)='object');

-- batch span writer for the shop service (telemetry only: never part of the business ledger)
CREATE FUNCTION obs.record_spans(p_run uuid, p_spans jsonb) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE n integer;
BEGIN
  IF jsonb_typeof(p_spans)<>'array' OR jsonb_array_length(p_spans)>500 THEN
    RAISE EXCEPTION 'spans must be an array of at most 500' USING ERRCODE='NW400'; END IF;
  INSERT INTO obs.span(run,trace,span,parent,service,peer,route,start_at,duration_us,status,attempt,attrs)
  SELECT p_run, e->>'trace', e->>'span', NULL, 'shop', NULL, e->>'route', (e->>'start')::timestamptz,
         (e->>'dur_us')::bigint, e->>'status', coalesce((e->>'attempt')::int,1), coalesce(e->'attrs','{}'::jsonb)
    FROM jsonb_array_elements(p_spans) e
  ON CONFLICT DO NOTHING;
  GET DIAGNOSTICS n = ROW_COUNT;
  RETURN n;
END $$;

CREATE TABLE obs.deploy (
  service text NOT NULL,
  at timestamptz NOT NULL,
  image ctl.digest NOT NULL,
  config ctl.digest NOT NULL,
  kind text NOT NULL,
  PRIMARY KEY (service,at),
  CHECK (kind IN ('deploy','config'))
);
CREATE TRIGGER immut_obs_deploy BEFORE UPDATE OR DELETE ON obs.deploy FOR EACH ROW EXECUTE FUNCTION ctl.no_mutation();
CREATE FUNCTION obs.record_deploy(p_service text, p_at timestamptz, p_image ctl.digest, p_config ctl.digest, p_kind text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
  INSERT INTO obs.deploy(service,at,image,config,kind) VALUES (p_service,p_at,p_image,p_config,p_kind) $$;

-- an assessment is evidence-bound: it needs the prediction AND an observation made after its registration
CREATE FUNCTION ctl.assess(p_incident uuid, p_epoch ctl.nn, p_producer uuid, p_step text, p_pred uuid, p_key ctl.digest,
                           p_attempt int, p_outcome ctl.claim_result, p_reason text)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
  PERFORM ctl.append_event(p_incident,p_epoch,p_producer,p_step,'ASSESSMENT',
        jsonb_build_object('pred',p_pred,'key',p_key,'attempt',p_attempt,'outcome',p_outcome,'reason',p_reason));
  INSERT INTO ctl.assessment(incident,pred,key,attempt,outcome,reason) VALUES (p_incident,p_pred,p_key,p_attempt,p_outcome,p_reason)
  ON CONFLICT DO NOTHING;
END $$;

-- a follow-up investigation after a refused/inconclusive one (same scope, parent link)
CREATE FUNCTION ctl.open_child(p_parent uuid, p_protocol ctl.digest, p_deadline timestamptz, p_projection ctl.doc DEFAULT '{}')
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE par ctl.incident%ROWTYPE; v uuid := gen_random_uuid();
BEGIN
  SELECT * INTO par FROM ctl.incident WHERE id=p_parent;
  IF NOT FOUND THEN RAISE EXCEPTION 'no such parent' USING ERRCODE='NW404'; END IF;
  IF par.phase NOT IN ('REFUSED','INCONCLUSIVE') THEN
    RAISE EXCEPTION 'a follow-up needs a REFUSED or INCONCLUSIVE parent, not %', par.phase USING ERRCODE='NW409'; END IF;
  INSERT INTO ctl.incident(id,scope,parent,protocol,created,deadline,phase,projection)
  VALUES (v,par.scope,p_parent,p_protocol,now(),p_deadline,'DETECTED',p_projection);
  RETURN v;
EXCEPTION WHEN unique_violation THEN
  RAISE EXCEPTION 'an incident is already active' USING ERRCODE='NW409';
END $$;

-- 'healthy' is the calibration baseline, not something an operator would deploy as a fix
UPDATE ctl.release SET eligible=false WHERE service='shop' AND image=encode(sha256(convert_to('shoplite:healthy','UTF8')),'hex');

REVOKE EXECUTE ON FUNCTION obs.record_spans, obs.record_deploy, ctl.assess, ctl.open_child FROM PUBLIC;
GRANT EXECUTE ON FUNCTION obs.record_spans TO nw_shop;
GRANT EXECUTE ON FUNCTION obs.record_deploy TO nw_runner;
GRANT EXECUTE ON FUNCTION ctl.assess, ctl.open_child TO nw_agent;
GRANT SELECT ON obs.span, obs.deploy TO nw_probe2;
GRANT SELECT ON ctl.release, ctl.target TO nw_agent;
ALTER ROLE nw_probe2 SET default_transaction_read_only = on;
ALTER ROLE nw_probe2 SET statement_timeout = '2s';
COMMIT;
