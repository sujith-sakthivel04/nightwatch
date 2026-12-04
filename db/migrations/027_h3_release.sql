-- IncidentBench extension case H3 (mild flaky deploy). Not eligible by default; the case setup sets eligibility per scenario.
BEGIN;
INSERT INTO ctl.release(service,image,config,schema_ver,eligible)
VALUES ('shop', encode(sha256(convert_to('shoplite:v6','UTF8')),'hex'), encode(sha256(convert_to('config:default','UTF8')),'hex'), 1, false);
COMMIT;
