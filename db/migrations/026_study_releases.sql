-- Releases used only by the operating-characteristics study (a fix with a small leftover defect, and correct-but-slow fixes).
-- NOT eligible: IncidentBench candidate sets and the live agent never see them; the study switches eligibility per run.
BEGIN;
INSERT INTO ctl.release(service,image,config,schema_ver,eligible)
SELECT 'shop', encode(sha256(convert_to('shoplite:'||n,'UTF8')),'hex'), encode(sha256(convert_to('config:default','UTF8')),'hex'), 1, false
  FROM unnest(ARRAY['v5p5','v5p10','v5p30','v5p60','v5p100','v5s60','v5s250']) AS n;
COMMIT;
