BEGIN;
-- Each schema belongs to its designated owner. Logical databases may be deployed on one PostgreSQL instance. No FK spans separate databases.
CREATE SCHEMA ctl;
CREATE SCHEMA shop;
CREATE SCHEMA eval;
CREATE SCHEMA obs;
CREATE DOMAIN ctl.digest AS text CHECK (VALUE ~ '^[a-f0-9]{64}$');
CREATE DOMAIN ctl.nn AS bigint CHECK (VALUE >= 0);
CREATE DOMAIN ctl.doc AS jsonb CHECK (jsonb_typeof(VALUE) = 'object');
CREATE TYPE ctl.phase AS ENUM ('DETECTED','LOCALIZED','INVESTIGATING','REPLAY_PENDING','REPLAYING','ASSESSING','VERIFIED_REPLAY','REFUSED','INCONCLUSIVE','ESCALATED','ABORTED');
CREATE TYPE ctl.arm_name AS ENUM ('B','C','F');
CREATE TYPE ctl.action_state AS ENUM ('AUTHORIZED','STARTED','APPLIED','QUARANTINED','REVOKED','EXPIRED','INVALIDATED');
CREATE TYPE ctl.claim_result AS ENUM ('SUPPORTS','UNSUPPORTED','CONTRADICTS','INCONCLUSIVE');

CREATE TABLE ctl.principal_scope (
  op uuid NOT NULL,
  scope uuid NOT NULL,
  role text NOT NULL,
  PRIMARY KEY (op,scope),
  CHECK (role IN ('viewer','operator'))
);

CREATE TABLE ctl.session (
  token_hash ctl.digest NOT NULL,
  op uuid NOT NULL,
  scope uuid NOT NULL,
  csrf_nonce uuid NOT NULL,
  expires timestamptz NOT NULL,
  revoked timestamptz NULL,
  PRIMARY KEY (token_hash),
  FOREIGN KEY (op,scope) REFERENCES ctl.principal_scope (op,scope) ON UPDATE RESTRICT ON DELETE RESTRICT
);

CREATE TABLE ctl.protocol (
  hash ctl.digest NOT NULL,
  version integer NOT NULL,
  manifest ctl.doc NOT NULL,
  PRIMARY KEY (hash),
  CHECK (version > 0)
);

CREATE TABLE ctl.incident (
  id uuid NOT NULL,
  scope uuid NOT NULL,
  parent uuid NULL,
  protocol ctl.digest NOT NULL,
  created timestamptz NOT NULL,
  deadline timestamptz NOT NULL,
  phase ctl.phase NOT NULL,
  seq ctl.nn NOT NULL DEFAULT 0,
  epoch ctl.nn NOT NULL DEFAULT 0,
  owner uuid NULL,
  lease_until timestamptz NULL,
  projection ctl.doc NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (scope,id),
  FOREIGN KEY (scope,parent) REFERENCES ctl.incident (scope,id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (protocol) REFERENCES ctl.protocol (hash) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (parent IS DISTINCT FROM id),
  CHECK (deadline > created),
  CHECK ((owner IS NULL) = (lease_until IS NULL))
);

CREATE TABLE ctl.event (
  incident uuid NOT NULL,
  seq ctl.nn NOT NULL,
  event_id uuid NOT NULL,
  producer_op uuid NOT NULL,
  step text NOT NULL,
  kind text NOT NULL,
  at timestamptz NOT NULL,
  body ctl.doc NOT NULL,
  hash ctl.digest NOT NULL,
  PRIMARY KEY (incident,seq),
  UNIQUE (event_id),
  UNIQUE (incident,producer_op,step),
  FOREIGN KEY (incident) REFERENCES ctl.incident (id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (seq > 0)
);

CREATE TABLE ctl.dispatch (
  incident uuid NOT NULL,
  kind text NOT NULL,
  slot integer NOT NULL,
  epoch ctl.nn NOT NULL,
  request_hash ctl.digest NOT NULL,
  status text NOT NULL,
  usage ctl.doc NULL,
  PRIMARY KEY (incident,kind,slot),
  FOREIGN KEY (incident) REFERENCES ctl.incident (id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK ((kind='MODEL' AND slot BETWEEN 1 AND 4) OR (kind='PROBE' AND slot BETWEEN 1 AND 8)),
  CHECK (status IN ('RESERVED','RETURNED','UNKNOWN'))
);

CREATE TABLE ctl.hypothesis (
  incident uuid NOT NULL,
  id uuid NOT NULL,
  rev integer NOT NULL,
  subject text NOT NULL,
  category text NOT NULL,
  claim text NOT NULL,
  reg_seq ctl.nn NOT NULL,
  PRIMARY KEY (incident,id,rev),
  FOREIGN KEY (incident,reg_seq) REFERENCES ctl.event (incident,seq) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (rev >= 1),
  CHECK (category IN ('bad_deploy','config_error','slow_dependency','retry_amplification'))
);

CREATE TABLE ctl.prediction (
  incident uuid NOT NULL,
  id uuid NOT NULL,
  hyp uuid NOT NULL,
  rev integer NOT NULL,
  key ctl.digest NOT NULL,
  rule text NOT NULL,
  expected ctl.doc NOT NULL,
  reg_seq ctl.nn NOT NULL,
  cutoff timestamptz NOT NULL,
  PRIMARY KEY (incident,id),
  UNIQUE (incident,id,key),
  FOREIGN KEY (incident,hyp,rev) REFERENCES ctl.hypothesis (incident,id,rev) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (incident,reg_seq) REFERENCES ctl.event (incident,seq) ON UPDATE RESTRICT ON DELETE RESTRICT
);

CREATE TABLE ctl.observation (
  incident uuid NOT NULL,
  key ctl.digest NOT NULL,
  attempt integer NOT NULL,
  seq ctl.nn NOT NULL,
  source ctl.digest NOT NULL,
  lineage ctl.digest NOT NULL,
  from_at timestamptz NOT NULL,
  to_at timestamptz NOT NULL,
  watermark text NOT NULL,
  data ctl.doc NOT NULL,
  quality ctl.doc NOT NULL,
  PRIMARY KEY (incident,key,attempt),
  FOREIGN KEY (incident,seq) REFERENCES ctl.event (incident,seq) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (attempt > 0 AND from_at < to_at)
);

CREATE TABLE ctl.assessment (
  incident uuid NOT NULL,
  pred uuid NOT NULL,
  key ctl.digest NOT NULL,
  attempt integer NOT NULL,
  outcome ctl.claim_result NOT NULL,
  reason text NOT NULL,
  PRIMARY KEY (incident,pred,key,attempt),
  FOREIGN KEY (incident,pred,key) REFERENCES ctl.prediction (incident,id,key) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (incident,key,attempt) REFERENCES ctl.observation (incident,key,attempt) ON UPDATE RESTRICT ON DELETE RESTRICT
);

CREATE TABLE ctl.release (
  service text NOT NULL,
  image ctl.digest NOT NULL,
  config ctl.digest NOT NULL,
  schema_ver integer NOT NULL,
  eligible boolean NOT NULL,
  PRIMARY KEY (service,image,config),
  CHECK (schema_ver >= 1),
  CHECK (service IN ('gateway','orders','payments'))
);

CREATE TABLE ctl.target (
  service text NOT NULL,
  incarnation uuid NOT NULL,
  generation ctl.nn NOT NULL,
  image ctl.digest NOT NULL,
  config ctl.digest NOT NULL,
  state text NOT NULL,
  PRIMARY KEY (service),
  FOREIGN KEY (service,image,config) REFERENCES ctl.release (service,image,config) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (state IN ('READY','QUARANTINED'))
);

CREATE TABLE ctl.experiment (
  id uuid NOT NULL,
  incident uuid NOT NULL,
  service text NOT NULL,
  incarnation uuid NOT NULL,
  base_gen ctl.nn NOT NULL,
  img0 ctl.digest NOT NULL,
  cfg0 ctl.digest NOT NULL,
  img1 ctl.digest NOT NULL,
  cfg1 ctl.digest NOT NULL,
  protocol ctl.digest NOT NULL,
  plan ctl.digest NOT NULL,
  deadline timestamptz NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (incident),
  FOREIGN KEY (incident) REFERENCES ctl.incident (id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (protocol) REFERENCES ctl.protocol (hash) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (service) REFERENCES ctl.target (service) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (service,img0,cfg0) REFERENCES ctl.release (service,image,config) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (service,img1,cfg1) REFERENCES ctl.release (service,image,config) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK ((img0 <> img1) <> (cfg0 <> cfg1))
);

CREATE TABLE ctl.arm (
  exp uuid NOT NULL,
  label ctl.arm_name NOT NULL,
  run uuid NOT NULL,
  attempt uuid NOT NULL,
  state text NOT NULL,
  PRIMARY KEY (exp,label),
  UNIQUE (run),
  UNIQUE (attempt),
  UNIQUE (run,attempt),
  FOREIGN KEY (exp) REFERENCES ctl.experiment (id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (state IN ('PLANNED','RUNNING','CLOSING','CLOSED','FAILED'))
);

CREATE TABLE ctl.manifest (
  run uuid NOT NULL,
  kind text NOT NULL,
  attempt uuid NOT NULL,
  protocol ctl.digest NOT NULL,
  bytes ctl.nn NOT NULL,
  digest ctl.digest NOT NULL,
  producer text NOT NULL,
  payload ctl.doc NOT NULL,
  PRIMARY KEY (run,kind),
  FOREIGN KEY (run,attempt) REFERENCES ctl.arm (run,attempt) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (protocol) REFERENCES ctl.protocol (hash) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (kind IN ('WORKLOAD','DRIVER','LEDGER','TELEMETRY'))
);

CREATE TABLE ctl.receipt (
  id uuid NOT NULL,
  incident uuid NOT NULL,
  digest ctl.digest NOT NULL,
  decision ctl.phase NOT NULL,
  reason text NOT NULL,
  evidence ctl.doc NOT NULL,
  issued timestamptz NOT NULL,
  expires timestamptz NOT NULL,
  PRIMARY KEY (id),
  UNIQUE (incident),
  UNIQUE (digest),
  UNIQUE (incident,id),
  FOREIGN KEY (incident) REFERENCES ctl.experiment (incident) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (decision IN ('VERIFIED_REPLAY','REFUSED','INCONCLUSIVE')),
  CHECK (expires > issued)
);

CREATE TABLE ctl.command (
  op uuid NOT NULL,
  scope uuid NOT NULL,
  key uuid NOT NULL,
  incident uuid NOT NULL,
  verb text NOT NULL,
  intent ctl.digest NOT NULL,
  result ctl.doc NOT NULL,
  created timestamptz NOT NULL,
  PRIMARY KEY (op,scope,key),
  FOREIGN KEY (op,scope) REFERENCES ctl.principal_scope (op,scope) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (scope,incident) REFERENCES ctl.incident (scope,id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (verb IN ('approve','revoke'))
);

CREATE TABLE ctl.action (
  id uuid NOT NULL,
  incident uuid NOT NULL,
  receipt uuid NOT NULL,
  service text NOT NULL,
  incarnation uuid NOT NULL,
  expected_gen ctl.nn NOT NULL,
  approved_by uuid NOT NULL,
  scope uuid NOT NULL,
  status ctl.action_state NOT NULL,
  expires timestamptz NOT NULL,
  started timestamptz NULL,
  observed ctl.doc NULL,
  PRIMARY KEY (id),
  UNIQUE (incident,receipt),
  FOREIGN KEY (incident,receipt) REFERENCES ctl.receipt (incident,id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (scope,incident) REFERENCES ctl.incident (scope,id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (approved_by,scope) REFERENCES ctl.principal_scope (op,scope) ON UPDATE RESTRICT ON DELETE RESTRICT,
  FOREIGN KEY (service) REFERENCES ctl.target (service) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK ((status IN ('STARTED','APPLIED','QUARANTINED')) = (started IS NOT NULL))
);

CREATE TABLE obs.span (
  run uuid NOT NULL,
  trace text NOT NULL,
  span text NOT NULL,
  parent text NULL,
  service text NOT NULL,
  peer text NULL,
  route text NOT NULL,
  start_at timestamptz NOT NULL,
  duration_us ctl.nn NOT NULL,
  status text NOT NULL,
  attempt integer NOT NULL,
  PRIMARY KEY (run,trace,span),
  CHECK (attempt >= 1)
);

CREATE TABLE shop.run_guard (
  run uuid NOT NULL,
  state text NOT NULL,
  sealed_at timestamptz NULL,
  PRIMARY KEY (run),
  CHECK (state IN ('OPEN','SEALED')),
  CHECK ((state='SEALED') = (sealed_at IS NOT NULL))
);

CREATE TABLE shop.intent (
  run uuid NOT NULL,
  req uuid NOT NULL,
  payload ctl.digest NOT NULL,
  basket jsonb NOT NULL,
  amount ctl.nn NOT NULL,
  currency text NOT NULL,
  state text NOT NULL,
  created timestamptz NOT NULL,
  PRIMARY KEY (run,req),
  FOREIGN KEY (run) REFERENCES shop.run_guard (run) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (jsonb_typeof(basket)='array' AND jsonb_array_length(basket) BETWEEN 1 AND 16),
  CHECK (amount <= 10000000 AND currency='INR'),
  CHECK (state IN ('PENDING','COMMITTED','REJECTED'))
);

CREATE TABLE shop.charge (
  run uuid NOT NULL,
  req uuid NOT NULL,
  id uuid NOT NULL,
  amount ctl.nn NOT NULL,
  currency text NOT NULL,
  at timestamptz NOT NULL,
  PRIMARY KEY (run,req),
  UNIQUE (id),
  FOREIGN KEY (run,req) REFERENCES shop.intent (run,req) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (amount <= 10000000 AND currency='INR')
);

CREATE TABLE shop.shop_order (
  run uuid NOT NULL,
  req uuid NOT NULL,
  id uuid NOT NULL,
  amount ctl.nn NOT NULL,
  currency text NOT NULL,
  at timestamptz NOT NULL,
  PRIMARY KEY (run,req),
  UNIQUE (id),
  FOREIGN KEY (run,req) REFERENCES shop.intent (run,req) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (amount <= 10000000 AND currency='INR')
);

CREATE TABLE eval.offer (
  run uuid NOT NULL,
  slot integer NOT NULL,
  req uuid NOT NULL,
  phase text NOT NULL,
  basket jsonb NOT NULL,
  expected text NOT NULL,
  amount ctl.nn NOT NULL,
  currency text NOT NULL,
  PRIMARY KEY (run,slot),
  UNIQUE (run,req),
  CHECK (slot >= 0),
  CHECK (phase IN ('WARM','MEASURE','CHALLENGE')),
  CHECK (expected IN ('ACCEPT','REJECT')),
  CHECK (amount <= 10000000 AND currency='INR'),
  CHECK (jsonb_typeof(basket)='array')
);

CREATE TABLE eval.attempt (
  run uuid NOT NULL,
  slot integer NOT NULL,
  n integer NOT NULL,
  outcome text NOT NULL,
  elapsed_us ctl.nn NULL,
  sent boolean NOT NULL,
  PRIMARY KEY (run,slot,n),
  FOREIGN KEY (run,slot) REFERENCES eval.offer (run,slot) ON UPDATE RESTRICT ON DELETE RESTRICT,
  CHECK (n >= 1),
  CHECK (outcome IN ('UNSENT','ACCEPTED','REJECTED','CONFLICT','UNKNOWN')),
  CHECK (sent = (outcome <> 'UNSENT'))
);

CREATE TABLE eval.assignment (
  id uuid NOT NULL,
  protocol ctl.digest NOT NULL,
  mechanism text NOT NULL,
  case_id text NOT NULL,
  split text NOT NULL,
  seed bigint NOT NULL,
  system text NOT NULL,
  repetition integer NOT NULL,
  status text NOT NULL,
  incident uuid NULL,
  result ctl.doc NULL,
  PRIMARY KEY (id),
  UNIQUE (protocol,case_id,seed,system,repetition),
  CHECK (split IN ('DEV','HOLDOUT')),
  CHECK (system IN ('S1','S2','S3')),
  CHECK (repetition >= 1),
  CHECK (status IN ('ASSIGNED','RUNNING','FINISHED','ABORTED','BUSY','INFRA_FAILED'))
);

-- Read paths and exclusivity
CREATE INDEX incident_list ON ctl.incident (scope,created DESC,id DESC);
CREATE INDEX incident_lease ON ctl.incident (phase,lease_until);
CREATE UNIQUE INDEX one_active_incident ON ctl.incident ((1)) WHERE phase IN ('DETECTED','LOCALIZED','INVESTIGATING','REPLAY_PENDING','REPLAYING','ASSESSING');
CREATE INDEX session_expiry ON ctl.session (expires);
CREATE INDEX dispatch_status ON ctl.dispatch (incident,status);
CREATE INDEX span_window ON obs.span (run,service,start_at);
CREATE INDEX action_expiry ON ctl.action (status,expires);
CREATE UNIQUE INDEX one_active_action ON ctl.action (service) WHERE status IN ('AUTHORIZED','STARTED','QUARANTINED');
COMMIT;
