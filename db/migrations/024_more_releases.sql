-- IncidentBench releases. Eligibility is per-scenario and is set by the scenario setup (the registry says what an operator may deploy).
BEGIN;
INSERT INTO ctl.release(service,image,config,schema_ver,eligible)
SELECT 'shop', encode(sha256(convert_to('shoplite:'||n,'UTF8')),'hex'), encode(sha256(convert_to('config:default','UTF8')),'hex'), 1, true
  FROM unnest(ARRAY['v1ok','v3','v4']) AS n;
COMMIT;
