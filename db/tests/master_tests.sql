-- Run as superuser after 010 + 020. Everything rolls back.
\set ON_ERROR_STOP on
BEGIN;
CREATE FUNCTION pg_temp.expect(who text, q text, code text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE format('SET LOCAL ROLE %I', who);
  EXECUTE q;
  RESET ROLE;
  RAISE EXCEPTION 'expected % as % but succeeded: %', code, who, q USING ERRCODE='XX999';
EXCEPTION WHEN OTHERS THEN
  RESET ROLE;
  IF SQLSTATE='XX999' THEN RAISE; END IF;
  IF SQLSTATE<>code THEN RAISE EXCEPTION 'expected % as % got % (%) for: %', code, who, SQLSTATE, SQLERRM, q; END IF;
END $$;

\set P '\'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\''
INSERT INTO ctl.protocol VALUES (:P, 1, '{}');
SELECT set_config('t.p', :P, true);
INSERT INTO ctl.release VALUES ('gateway', repeat('1',64), repeat('c',64), 1, true),
                               ('gateway', repeat('2',64), repeat('c',64), 1, true);
INSERT INTO ctl.target VALUES ('gateway','00000000-0000-0000-0000-0000000000a1',1,repeat('1',64),repeat('c',64),'READY');

-- ===== incident exclusivity, lease, epoch fencing =====
SELECT set_config('t.inc', (SELECT ctl.open_incident('00000000-0000-0000-0000-000000000001', :P, now()+interval '1 hour')::text), true);
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.open_incident('00000000-0000-0000-0000-000000000001', %L, now()+interval '1 hour')$q$, :P), 'NW409');
SELECT set_config('t.e1', (SELECT ctl.claim(current_setting('t.inc')::uuid,'00000000-0000-0000-0000-0000000000b1',interval '1 minute')::text), true);
DO $$ BEGIN ASSERT current_setting('t.e1')::int = 1, 'first claim must be epoch 1'; END $$;
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.claim(%L,'00000000-0000-0000-0000-0000000000b2',interval '1 minute')$q$, current_setting('t.inc')), 'NW409');
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.append_event(%L,99,'00000000-0000-0000-0000-0000000000c1','s1','K','{}')$q$, current_setting('t.inc')), 'NW409');

-- ===== direct writes are impossible; append-only holds even for the owner =====
SELECT pg_temp.expect('nw_agent', $q$INSERT INTO ctl.event(incident,seq,event_id,producer_op,step,kind,at,body,hash) VALUES (gen_random_uuid(),1,gen_random_uuid(),gen_random_uuid(),'x','k',now(),'{}',repeat('a',64))$q$, '42501');
SELECT pg_temp.expect('nw_agent', $q$UPDATE ctl.incident SET phase='VERIFIED_REPLAY'$q$, '42501');
SELECT pg_temp.expect('nw_agent', $q$SELECT * FROM ctl.event$q$, '42501');

-- ===== idempotent append; changed content refused; hash chain =====
DO $$ DECLARE i uuid := current_setting('t.inc')::uuid; p uuid := '00000000-0000-0000-0000-0000000000c1'; a int; b int; c int;
BEGIN
  SET LOCAL ROLE nw_agent;
  a := ctl.append_event(i,1,p,'detect','DETECTED','{"x":1}');
  b := ctl.append_event(i,1,p,'detect','DETECTED','{"x":1}');
  ASSERT a=1 AND b=1, 'replayed step must return the original seq';
  c := ctl.append_event(i,1,p,'loc','LOCALIZED','{"y":2}');
  ASSERT c=2;
  RESET ROLE;
  ASSERT (SELECT count(*) FROM ctl.event WHERE incident=i)=2;
  ASSERT (SELECT hash FROM ctl.event WHERE incident=i AND seq=2) <> (SELECT hash FROM ctl.event WHERE incident=i AND seq=1);
END $$;
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.append_event(%L,1,'00000000-0000-0000-0000-0000000000c1','detect','DETECTED','{"x":999}')$q$, current_setting('t.inc')), 'NW409');
SELECT pg_temp.expect('postgres', $q$UPDATE ctl.event SET body='{}'$q$, 'NW403');
SELECT pg_temp.expect('postgres', $q$DELETE FROM ctl.event$q$, 'NW403');
SELECT pg_temp.expect('postgres', $q$TRUNCATE ctl.event CASCADE$q$, 'NW403');

-- ===== phase machine =====
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.advance(%L,1,'REPLAYING')$q$, current_setting('t.inc')), 'NW409');
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.advance(%L,1,'VERIFIED_REPLAY')$q$, current_setting('t.inc')), 'NW403');
DO $$ DECLARE i uuid := current_setting('t.inc')::uuid; BEGIN
  SET LOCAL ROLE nw_agent;
  PERFORM ctl.advance(i,1,'LOCALIZED'); PERFORM ctl.advance(i,1,'INVESTIGATING');
  RESET ROLE;
END $$;

-- ===== dispatch budget =====
DO $$ DECLARE i uuid := current_setting('t.inc')::uuid; s int; BEGIN
  SET LOCAL ROLE nw_agent;
  FOR n IN 1..4 LOOP s := ctl.reserve_dispatch(i,1,'MODEL', encode(sha256(convert_to('m'||n,'UTF8')),'hex')); ASSERT s=n; END LOOP;
  ASSERT ctl.reserve_dispatch(i,1,'MODEL', encode(sha256(convert_to('m2','UTF8')),'hex'))=2, 'same request must reuse its slot';
  PERFORM ctl.settle_dispatch(i,1,'MODEL',1,'RETURNED','{"tokens":10}');
  RESET ROLE;
END $$;
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.reserve_dispatch(%L,1,'MODEL',%L)$q$, current_setting('t.inc'), repeat('9',64)), 'NW429');
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.settle_dispatch(%L,1,'MODEL',1,'RETURNED','{}')$q$, current_setting('t.inc')), 'NW409');

-- ===== predictions must precede observations =====
DO $$ DECLARE i uuid := current_setting('t.inc')::uuid; p uuid := '00000000-0000-0000-0000-0000000000c1';
  h uuid := '00000000-0000-0000-0000-0000000000d1'; k text := repeat('4',64); sp int; so int; BEGIN
  SET LOCAL ROLE nw_agent;
  PERFORM ctl.register_hypothesis(i,1,p,'h1',h,1,'gateway','bad_deploy','the new gateway build causes the failures');
  sp := ctl.register_prediction(i,1,p,'p1','00000000-0000-0000-0000-0000000000e1',h,1,k,'error_rate_drops_after_rollback','{"max":0.01}', now()+interval '10 minutes');
  so := ctl.record_observation(i,1,p,'o1',k,1,repeat('5',64),repeat('6',64),now()-interval '1 minute',now(),'wm','{"v":0.004}','{}');
  RESET ROLE;
  ASSERT so > sp, 'observation must follow its prediction';
END $$;
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.record_observation(%L,1,'00000000-0000-0000-0000-0000000000c1','o2',%L,1,%L,%L,now()-interval '1 minute',now(),'wm','{}','{}')$q$,
  current_setting('t.inc'), repeat('7',64), repeat('5',64), repeat('6',64)), 'NW422');

-- ===== shop: idempotency, wrong-charge-with-HTTP-200, seal =====
DO $$ DECLARE v_run uuid := '00000000-0000-0000-0000-0000000000f1'; r1 uuid := '00000000-0000-0000-0000-0000000000f2'; st text; BEGIN
  SET LOCAL ROLE nw_runner; PERFORM shop.open_run(v_run); RESET ROLE;
  SET LOCAL ROLE nw_shop;
  st := shop.begin_checkout(v_run,r1,'[{"sku":"a","q":1}]',3000,'INR'); ASSERT st='PENDING';
  st := shop.begin_checkout(v_run,r1,'[{"sku":"a","q":1}]',3000,'INR'); ASSERT st='PENDING', 'same payload returns original';
  PERFORM shop.commit_checkout(v_run,r1,3000,2999);                    -- the release charges 2999 for a 3000 basket
  PERFORM shop.commit_checkout(v_run,r1,3000,2999);                    -- idempotent
  RESET ROLE;
  ASSERT (SELECT count(*) FROM shop.charge c WHERE c.run=v_run)=1;
  ASSERT (SELECT amount FROM shop.charge c WHERE c.run=v_run AND c.req=r1)=2999, 'database records what the release actually charged';
END $$;
SELECT pg_temp.expect('nw_shop', $q$SELECT shop.begin_checkout('00000000-0000-0000-0000-0000000000f1','00000000-0000-0000-0000-0000000000f2','[{"sku":"a","q":2}]',6000,'INR')$q$, 'NW409');
SELECT pg_temp.expect('nw_shop', $q$SELECT shop.seal_run('00000000-0000-0000-0000-0000000000f1')$q$, '42501');
SELECT pg_temp.expect('nw_runner', $q$SELECT ctl.write_manifest('00000000-0000-0000-0000-0000000000f1','LEDGER','ledger',repeat('a',64),'{}')$q$, 'NW404');
DO $$ DECLARE v_run uuid := '00000000-0000-0000-0000-0000000000f1'; t1 timestamptz; t2 timestamptz; BEGIN
  SET LOCAL ROLE nw_runner; t1 := shop.seal_run(v_run); t2 := shop.seal_run(v_run); RESET ROLE;
  ASSERT t1=t2, 'seal is idempotent';
END $$;
SELECT pg_temp.expect('nw_shop', $q$SELECT shop.begin_checkout('00000000-0000-0000-0000-0000000000f1','00000000-0000-0000-0000-0000000000f9','[{"sku":"a","q":1}]',3000,'INR')$q$, 'NW423');
SELECT pg_temp.expect('nw_shop', $q$SELECT shop.commit_checkout('00000000-0000-0000-0000-0000000000f1','00000000-0000-0000-0000-0000000000f2',1,1)$q$, 'NW423');

-- ===== experiment, manifests, atomic verdict =====
INSERT INTO ctl.experiment(id,incident,service,incarnation,base_gen,img0,cfg0,img1,cfg1,protocol,plan,deadline)
VALUES ('00000000-0000-0000-0000-0000000000aa', current_setting('t.inc')::uuid,'gateway','00000000-0000-0000-0000-0000000000a1',1,
        repeat('1',64),repeat('c',64),repeat('2',64),repeat('c',64), :P, repeat('b',64), now()+interval '30 minutes');
INSERT INTO ctl.arm VALUES ('00000000-0000-0000-0000-0000000000aa','B','00000000-0000-0000-0000-0000000000f1','00000000-0000-0000-0000-0000000000a2','RUNNING'),
                           ('00000000-0000-0000-0000-0000000000aa','C','00000000-0000-0000-0000-0000000000f3','00000000-0000-0000-0000-0000000000a3','RUNNING'),
                           ('00000000-0000-0000-0000-0000000000aa','F','00000000-0000-0000-0000-0000000000f4','00000000-0000-0000-0000-0000000000a4','RUNNING');
SELECT pg_temp.expect('nw_runner', format($q$SELECT ctl.write_manifest('00000000-0000-0000-0000-0000000000f1','WORKLOAD','ledger',%L,'{}')$q$, :P), 'NW403');
SELECT pg_temp.expect('nw_agent',  format($q$SELECT ctl.write_manifest('00000000-0000-0000-0000-0000000000f1','WORKLOAD','controller',%L,'{}')$q$, :P), '42501');
DO $$ BEGIN SET LOCAL ROLE nw_runner; PERFORM shop.open_run('00000000-0000-0000-0000-0000000000f3'); RESET ROLE; END $$;
SELECT pg_temp.expect('nw_runner', format($q$SELECT ctl.write_manifest('00000000-0000-0000-0000-0000000000f3','LEDGER','ledger',%L,'{}')$q$, :P), 'NW423'); -- unsealed run
DO $$ BEGIN
  SET LOCAL ROLE nw_runner;
  PERFORM ctl.write_manifest('00000000-0000-0000-0000-0000000000f1','WORKLOAD','controller',current_setting('t.p'),'{"slots":600}');
  PERFORM ctl.write_manifest('00000000-0000-0000-0000-0000000000f1','LEDGER','ledger',current_setting('t.p'),'{"closed":true}');
  RESET ROLE;
END $$;
SELECT pg_temp.expect('nw_runner', format($q$SELECT ctl.write_manifest('00000000-0000-0000-0000-0000000000f1','LEDGER','ledger',%L,'{"closed":false}')$q$, :P), 'NW409'); -- no overwrite
SELECT pg_temp.expect('postgres', $q$UPDATE ctl.manifest SET payload='{}'$q$, 'NW403');

DO $$ DECLARE i uuid := current_setting('t.inc')::uuid; BEGIN
  SET LOCAL ROLE nw_agent;
  PERFORM ctl.advance(i,1,'REPLAY_PENDING'); PERFORM ctl.advance(i,1,'REPLAYING'); PERFORM ctl.advance(i,1,'ASSESSING');
  RESET ROLE;
END $$;
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.decide(%L,1,'VERIFIED_REPLAY','all checks passed','{}',interval '1 hour')$q$, current_setting('t.inc')), 'NW422'); -- 2 of 12 manifests
UPDATE ctl.arm SET state='CLOSED';   -- arms closed, but still only 2 of 12 manifests: the manifest gate alone must refuse
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.decide(%L,1,'VERIFIED_REPLAY','all checks passed','{}',interval '1 hour')$q$, current_setting('t.inc')), 'NW422');
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.decide(%L,1,'ESCALATED','x','{}',interval '1 hour')$q$, current_setting('t.inc')), 'NW400');
DO $$ DECLARE i uuid := current_setting('t.inc')::uuid; rid uuid; BEGIN
  SET LOCAL ROLE nw_agent;
  rid := ctl.decide(i,1,'REFUSED','green HTTP, one basket charged 2999 for 3000','{"mismatch":{"req":"r2","expected":3000,"actual":2999}}',interval '1 hour');
  RESET ROLE;
  ASSERT (SELECT phase FROM ctl.incident WHERE id=i)='REFUSED';
  ASSERT (SELECT owner FROM ctl.incident WHERE id=i) IS NULL, 'lease released with the verdict';
  ASSERT (SELECT count(*) FROM ctl.receipt WHERE incident=i)=1;
END $$;
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.decide(%L,1,'REFUSED','again','{}',interval '1 hour')$q$, current_setting('t.inc')), 'NW409'); -- terminal
SELECT pg_temp.expect('nw_agent', format($q$SELECT ctl.append_event(%L,1,gen_random_uuid(),'late','X','{}')$q$, current_setting('t.inc')), 'NW409'); -- no events after a verdict
SELECT pg_temp.expect('postgres', $q$UPDATE ctl.receipt SET decision='VERIFIED_REPLAY'$q$, 'NW403');
-- terminal incident frees the single active slot
DO $$ BEGIN SET LOCAL ROLE nw_agent; PERFORM ctl.open_incident('00000000-0000-0000-0000-000000000001', current_setting('t.p'), now()+interval '1 hour'); RESET ROLE; END $$;

-- ===== least privilege =====
SELECT pg_temp.expect('nw_probe2', $q$SELECT * FROM ctl.event$q$, '42501');
SELECT pg_temp.expect('nw_probe2', $q$SELECT * FROM shop.charge$q$, '42501');
SELECT pg_temp.expect('nw_probe2', $q$INSERT INTO obs.span VALUES (gen_random_uuid(),'t','s',NULL,'gateway',NULL,'/c',now(),1,'ok',1)$q$, '42501');
SELECT pg_temp.expect('nw_shop',   $q$SELECT * FROM ctl.incident$q$, '42501');
SELECT pg_temp.expect('nw_shop',   $q$SELECT * FROM shop.charge$q$, '42501');
SELECT pg_temp.expect('nw_shop',   $q$SELECT ctl.decide(gen_random_uuid(),1,'VERIFIED_REPLAY','x','{}',interval '1 hour')$q$, '42501');
SELECT pg_temp.expect('nw_reader', $q$INSERT INTO ctl.receipt VALUES (gen_random_uuid(),gen_random_uuid(),repeat('a',64),'VERIFIED_REPLAY','x','{}',now(),now()+interval '1 hour')$q$, '42501');
SELECT pg_temp.expect('nw_reader', $q$SELECT * FROM ctl.session$q$, '42501');
SELECT pg_temp.expect('nw_agent',  $q$SELECT shop.seal_run(gen_random_uuid())$q$, '42501');
ROLLBACK;
\echo 'MASTER SQL TESTS: ALL PASSED'
