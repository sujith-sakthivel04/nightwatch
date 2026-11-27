-- Replay lifecycle: experiment planning, arm state machine, seed data for the shop target.
BEGIN;
ALTER TABLE ctl.release DROP CONSTRAINT release_service_check;
ALTER TABLE ctl.release ADD CONSTRAINT release_service_check CHECK (service IN ('gateway','orders','payments','shop'));

CREATE FUNCTION ctl.plan_experiment(p_incident uuid, p_epoch ctl.nn, p_producer uuid, p_service text,
        p_img0 ctl.digest, p_cfg0 ctl.digest, p_img1 ctl.digest, p_cfg1 ctl.digest, p_protocol ctl.digest, p_plan ctl.digest,
        p_deadline timestamptz)
RETURNS TABLE(label ctl.arm_name, run uuid, attempt uuid) LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE r ctl.incident; t ctl.target%ROWTYPE; e uuid := gen_random_uuid(); l ctl.arm_name;
BEGIN
  r := ctl.assert_owner(p_incident,p_epoch);
  IF r.phase<>'REPLAY_PENDING' THEN RAISE EXCEPTION 'plan requires REPLAY_PENDING, not %', r.phase USING ERRCODE='NW409'; END IF;
  SELECT * INTO t FROM ctl.target WHERE service=p_service;
  IF NOT FOUND OR t.state<>'READY' THEN RAISE EXCEPTION 'target not ready' USING ERRCODE='NW409'; END IF;
  IF t.image<>p_img0 OR t.config<>p_cfg0 THEN RAISE EXCEPTION 'broken arm must be the live release' USING ERRCODE='NW422'; END IF;
  IF NOT (SELECT eligible FROM ctl.release WHERE service=p_service AND image=p_img1 AND config=p_cfg1) THEN
    RAISE EXCEPTION 'candidate release is not eligible' USING ERRCODE='NW422'; END IF;
  INSERT INTO ctl.experiment(id,incident,service,incarnation,base_gen,img0,cfg0,img1,cfg1,protocol,plan,deadline)
  VALUES (e,p_incident,p_service,t.incarnation,t.generation,p_img0,p_cfg0,p_img1,p_cfg1,p_protocol,p_plan,p_deadline);
  FOREACH l IN ARRAY ARRAY['B','C','F']::ctl.arm_name[] LOOP
    INSERT INTO ctl.arm(exp,label,run,attempt,state) VALUES (e,l,gen_random_uuid(),gen_random_uuid(),'PLANNED');
  END LOOP;
  PERFORM ctl.append_event(p_incident,p_epoch,p_producer,'plan','EXPERIMENT_PLANNED',
        jsonb_build_object('experiment',e,'img0',p_img0,'img1',p_img1,'plan',p_plan));
  RETURN QUERY SELECT a.label, a.run, a.attempt FROM ctl.arm a WHERE a.exp=e ORDER BY a.label;
END $$;

CREATE FUNCTION ctl.arm_transition(p_run uuid, p_to text) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE a ctl.arm%ROWTYPE; n int;
BEGIN
  SELECT * INTO a FROM ctl.arm WHERE run=p_run FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'unknown run' USING ERRCODE='NW404'; END IF;
  IF p_to='FAILED' THEN
    IF a.state IN ('CLOSED','FAILED') THEN RAISE EXCEPTION 'arm already %', a.state USING ERRCODE='NW409'; END IF;
  ELSIF (a.state,p_to) NOT IN (('PLANNED','RUNNING'),('RUNNING','CLOSING'),('CLOSING','CLOSED')) THEN
    RAISE EXCEPTION 'illegal arm transition % -> %', a.state, p_to USING ERRCODE='NW409';
  END IF;
  IF p_to='CLOSED' THEN
    SELECT count(DISTINCT kind) INTO n FROM ctl.manifest WHERE run=p_run;
    IF n<>4 THEN RAISE EXCEPTION 'cannot close arm with % of 4 manifests', n USING ERRCODE='NW422'; END IF;
    IF NOT EXISTS (SELECT 1 FROM shop.run_guard WHERE run=p_run AND state='SEALED') THEN
      RAISE EXCEPTION 'cannot close an unsealed run' USING ERRCODE='NW423'; END IF;
  END IF;
  UPDATE ctl.arm SET state=p_to WHERE run=p_run;
END $$;

CREATE FUNCTION ctl.register_protocol(p_hash ctl.digest, p_version int, p_manifest ctl.doc) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE ex ctl.protocol%ROWTYPE;
BEGIN
  IF p_hash <> encode(sha256(convert_to(p_manifest::text,'UTF8')),'hex') THEN
    RAISE EXCEPTION 'protocol hash does not match its manifest' USING ERRCODE='NW422'; END IF;
  INSERT INTO ctl.protocol(hash,version,manifest) VALUES (p_hash,p_version,p_manifest) ON CONFLICT DO NOTHING;
END $$;

REVOKE EXECUTE ON FUNCTION ctl.plan_experiment, ctl.arm_transition, ctl.register_protocol FROM PUBLIC;
GRANT EXECUTE ON FUNCTION ctl.register_protocol TO nw_agent;
GRANT EXECUTE ON FUNCTION ctl.plan_experiment TO nw_agent;
GRANT EXECUTE ON FUNCTION ctl.arm_transition TO nw_runner;
GRANT SELECT ON ctl.manifest, ctl.arm, ctl.experiment TO nw_runner;   -- the runner verifies its own closures

-- Seed: the shop target as deployed in the demo. Image/config ids are sha256 of stable names (nightwatch/replay/ids.py).
INSERT INTO ctl.release(service,image,config,schema_ver,eligible)
SELECT 'shop', encode(sha256(convert_to('shoplite:'||n,'UTF8')),'hex'), encode(sha256(convert_to('config:default','UTF8')),'hex'), 1, true
  FROM unnest(ARRAY['healthy','v2','v1r','v2fix']) AS n;
INSERT INTO ctl.target(service,incarnation,generation,image,config,state)
VALUES ('shop','5e9c0000-0000-4000-8000-000000000001',1,
        encode(sha256(convert_to('shoplite:v2','UTF8')),'hex'), encode(sha256(convert_to('config:default','UTF8')),'hex'), 'READY');
COMMIT;
