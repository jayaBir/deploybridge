CREATE SCHEMA b1 AUTHORIZATION db_flow;
REVOKE ALL ON SCHEMA b1 FROM PUBLIC;
GRANT USAGE ON SCHEMA b1 TO db_api,db_dispatch;

-- Installation and roster are operator-owned, never provisioned by the dashboard.
CREATE TABLE b1.installations(
 tenant uuid PRIMARY KEY REFERENCES bridge.tenants,
 region text NOT NULL, enabled boolean NOT NULL DEFAULT true,
 worker name NOT NULL DEFAULT 'db_dispatch' UNIQUE,
 renewable boolean NOT NULL DEFAULT true, valid_until timestamptz NOT NULL DEFAULT now(),
 revision int NOT NULL DEFAULT 0);
CREATE TABLE b1.roster(
 tenant uuid REFERENCES b1.installations, principal uuid, person uuid NOT NULL,
 membership text NOT NULL, seat text NOT NULL CHECK(seat IN ('analyst','supervisor','security','auditor','admin')),
 enroll boolean NOT NULL DEFAULT false, active boolean NOT NULL DEFAULT true,
 PRIMARY KEY(tenant,principal), FOREIGN KEY(tenant,principal) REFERENCES bridge.memberships ON DELETE CASCADE,
 CHECK(membership <> 'source' OR (seat='analyst' AND NOT enroll)));
CREATE TABLE b1.profiles(
 tenant uuid REFERENCES b1.installations, revision int, spec jsonb NOT NULL, digest text NOT NULL,
 PRIMARY KEY(tenant,revision));
CREATE TABLE b1.cases(
 tenant uuid, ticket text CHECK(ticket ~ '^INC[0-9]{7}$'), revision int NOT NULL,
 submitted_by uuid NOT NULL, operation uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(),
 destination text, digest text, expires timestamptz NOT NULL,
 state text NOT NULL CHECK(state IN ('hold','pending','ready','rejected','manual','uncertain','recorded')),
 PRIMARY KEY(tenant,ticket), FOREIGN KEY(tenant,revision) REFERENCES b1.profiles);
CREATE TABLE b1.evidence(
 tenant uuid, ticket text, facts jsonb NOT NULL, expires timestamptz NOT NULL,
 revoked boolean NOT NULL DEFAULT false,
 PRIMARY KEY(tenant,ticket), FOREIGN KEY(tenant,ticket) REFERENCES b1.cases);
CREATE TABLE b1.decisions(
 tenant uuid, ticket text, seat text NOT NULL CHECK(seat IN ('supervisor','security')),
 principal uuid NOT NULL, person uuid NOT NULL, digest text NOT NULL, accepted boolean NOT NULL,
 PRIMARY KEY(tenant,ticket,seat), UNIQUE(tenant,ticket,person), UNIQUE(tenant,ticket,principal),
 FOREIGN KEY(tenant,ticket) REFERENCES b1.cases);
CREATE TABLE b1.assignments(
 tenant uuid, ticket text, operation uuid UNIQUE NOT NULL, destination text NOT NULL, receipt text NOT NULL,
 PRIMARY KEY(tenant,ticket), FOREIGN KEY(tenant,ticket) REFERENCES b1.cases);
CREATE TABLE b1.history(
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, tenant uuid REFERENCES b1.installations,
 ticket text, event text NOT NULL, principal uuid, at timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY(tenant,ticket) REFERENCES b1.cases);

DO $$ DECLARE n text; BEGIN
 FOREACH n IN ARRAY ARRAY['installations','roster','profiles','cases','evidence','decisions','assignments','history'] LOOP
  EXECUTE format('ALTER TABLE b1.%I ENABLE ROW LEVEL SECURITY',n);
  EXECUTE format('ALTER TABLE b1.%I FORCE ROW LEVEL SECURITY',n);
  EXECUTE format('CREATE POLICY internal ON b1.%I TO db_flow USING(true) WITH CHECK(true)',n);
 END LOOP;
END $$;
GRANT SELECT ON ALL TABLES IN SCHEMA b1 TO db_flow;
GRANT INSERT ON b1.profiles,b1.cases,b1.evidence,b1.decisions,b1.assignments,b1.history TO db_flow;
GRANT UPDATE(revision,valid_until) ON b1.installations TO db_flow;
GRANT UPDATE(active) ON b1.roster TO db_flow;
GRANT UPDATE(state) ON b1.cases TO db_flow;
GRANT UPDATE(expires),DELETE ON b1.evidence TO db_flow;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA b1 TO db_flow;

SET LOCAL ROLE db_flow;
CREATE FUNCTION b1.actor() RETURNS b1.roster LANGUAGE sql SECURITY DEFINER
 SET search_path=pg_catalog,b1 AS $$
 SELECT r.* FROM bridge.identity() i JOIN roster r USING(tenant,principal)
 JOIN bridge.memberships m USING(tenant,principal)
 WHERE r.active AND m.role=r.membership AND i.role=m.role FOR SHARE OF r,m
$$;

CREATE FUNCTION b1.route(specification jsonb,depot text,gateway text,carrier text)
RETURNS text LANGUAGE sql IMMUTABLE SET search_path=pg_catalog AS $$
 SELECT CASE WHEN gateway='fault' AND carrier='healthy'
 THEN specification->'depots'->>depot END
$$;

CREATE FUNCTION b1.configure(specification jsonb, prior int, confirmation text) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,b1 AS $$
DECLARE a roster:=actor(); site installations; d text; days int; preview jsonb;
BEGIN
 IF a.enroll IS NOT TRUE THEN RETURN NULL; END IF;
 SELECT * INTO STRICT site FROM installations WHERE tenant=a.tenant FOR UPDATE;
 IF NOT site.enabled OR specification->>'region' IS DISTINCT FROM site.region
 OR site.region <> 'eu-west-1' OR prior<0 OR prior IS NULL
 OR specification->>'playbook' IS DISTINCT FROM 'Gateway fault with healthy carrier: escalate to depot operations.'
 OR NOT (specification ?& ARRAY['days','depots'])
 OR jsonb_typeof(specification->'days') <> 'number' OR specification->>'days' !~ '^[1-7]$'
 OR specification->'depots'='{}'::jsonb
 OR jsonb_typeof(specification->'depots') <> 'object'
 OR specification - ARRAY['region','days','depots','playbook'] <> '{}'::jsonb
 THEN RETURN NULL; END IF;
 IF EXISTS(SELECT FROM jsonb_each_text(specification->'depots')
   WHERE key NOT IN ('NORTH','N01','SOUTH','S01') OR value IS DISTINCT FROM
    CASE WHEN key IN ('NORTH','N01') THEN 'OPS-NORTH' ELSE 'OPS-SOUTH' END)
 THEN RETURN NULL; END IF;
 days:=(specification->>'days')::int;
 d:=a1.fingerprint(jsonb_build_array(a.tenant,prior+1,specification));
 preview:=jsonb_build_object('revision',prior+1,'digest',d,'config',specification,
   'replay',(SELECT jsonb_object_agg(alias,jsonb_build_object(
     'gateway_fault',route(specification,alias,'fault','healthy'),
     'conflict',coalesce(route(specification,alias,'fault','outage'),'hold')))
     FROM jsonb_object_keys(specification->'depots') AS alias));
 IF confirmation IS NULL THEN
   IF prior=site.revision THEN RETURN preview; END IF;
   RETURN NULL;
 END IF;
 IF d<>confirmation THEN RETURN NULL; END IF;
 IF site.revision=prior+1 AND EXISTS(SELECT FROM profiles WHERE tenant=a.tenant AND revision=site.revision AND digest=d)
 THEN RETURN preview; END IF;
 IF prior<>site.revision THEN RETURN NULL; END IF;
 INSERT INTO profiles VALUES(a.tenant,prior+1,specification,d);
 UPDATE installations SET revision=prior+1 WHERE tenant=a.tenant;
 UPDATE evidence SET expires=least(expires,(facts->>'time')::timestamptz+days*interval '24 hours') WHERE tenant=a.tenant;
 INSERT INTO history(tenant,event,principal) VALUES(a.tenant,'enabled revision '||(prior+1),a.principal);
 RETURN preview;
END $$;

CREATE FUNCTION b1.bound(c b1.cases, facts jsonb, p b1.profiles) RETURNS text
LANGUAGE sql SET search_path=pg_catalog,b1 AS $$
 SELECT a1.fingerprint(jsonb_build_array(c.tenant,c.ticket,c.operation,c.destination,
   c.revision,p.digest,facts,extract(epoch FROM c.expires),c.submitted_by))
$$;

CREATE FUNCTION b1.intake(k text,depot text,observed timestamptz,gateway text,carrier text)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,b1 SET timezone='UTC' AS $$
DECLARE a roster:=actor(); site installations; p profiles; f jsonb; c cases; deadline timestamptz;
BEGIN
 IF a.seat IS DISTINCT FROM 'analyst' THEN RETURN NULL; END IF;
 SELECT * INTO STRICT site FROM installations WHERE tenant=a.tenant FOR UPDATE;
 SELECT * INTO p FROM profiles WHERE tenant=a.tenant AND revision=site.revision;
 IF NOT FOUND OR NOT site.enabled OR site.region<>p.spec->>'region'
 OR (p.spec->'depots'->>depot) IS NULL OR k IS NULL OR k !~ '^INC[0-9]{7}$'
 OR gateway IS NULL OR carrier IS NULL OR gateway NOT IN ('fault','healthy','unknown')
 OR carrier NOT IN ('outage','healthy','unknown') OR observed IS NULL OR observed>clock_timestamp()
 THEN RETURN NULL; END IF;
 deadline:=observed+(p.spec->>'days')::int*interval '24 hours';
 IF deadline<=clock_timestamp() THEN RETURN NULL; END IF;
 f:=jsonb_build_object('depot',depot,'time',observed,'gateway',gateway,'carrier',carrier);
 SELECT * INTO c FROM cases WHERE tenant=a.tenant AND ticket=k;
 IF FOUND THEN
   IF c.submitted_by=a.person AND EXISTS(SELECT FROM evidence WHERE tenant=a.tenant AND ticket=k
      AND facts=f AND NOT revoked AND expires>clock_timestamp()) THEN RETURN 'duplicate'; END IF;
   RETURN NULL;
 END IF;
 c.tenant:=a.tenant; c.ticket:=k; c.submitted_by:=a.person; c.operation:=gen_random_uuid();
 c.revision:=site.revision; c.expires:=least(deadline,clock_timestamp()+interval '30 minutes');
 c.state:='hold';
 c.destination:=route(p.spec,depot,gateway,carrier);
 IF c.destination IS NOT NULL THEN
   c.state:='pending'; c.digest:=bound(c,f,p);
 END IF;
 INSERT INTO cases SELECT c.*;
 INSERT INTO evidence VALUES(a.tenant,k,f,deadline,false);
 INSERT INTO history(tenant,ticket,event,principal) VALUES(a.tenant,k,'duty queue: '||c.state,a.principal);
 RETURN c.state;
END $$;

-- Callers lock the installation first, serializing local operations per tenant.
CREATE FUNCTION b1.valid(c b1.cases, site b1.installations) RETURNS boolean
LANGUAGE plpgsql SET search_path=pg_catalog,b1 AS $$
DECLARE p profiles; e evidence;
BEGIN
 SELECT * INTO p FROM profiles WHERE tenant=c.tenant AND revision=c.revision;
 SELECT * INTO e FROM evidence WHERE tenant=c.tenant AND ticket=c.ticket FOR SHARE;
 RETURN site.enabled AND site.revision=c.revision AND site.region=p.spec->>'region'
   AND site.region='eu-west-1' AND NOT e.revoked AND e.expires>clock_timestamp()
   AND c.destination=route(p.spec,e.facts->>'depot',e.facts->>'gateway',e.facts->>'carrier')
   AND c.digest=bound(c,e.facts,p) AND c.expires>clock_timestamp();
END $$;

CREATE FUNCTION b1.decide(k text, expected text, approve boolean) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,b1 AS $$
DECLARE a roster:=actor(); site installations; c cases;
BEGIN
 IF a.seat IS NULL OR a.seat NOT IN ('supervisor','security') OR approve IS NULL THEN RETURN NULL; END IF;
 SELECT * INTO STRICT site FROM installations WHERE tenant=a.tenant FOR UPDATE;
 SELECT * INTO c FROM cases WHERE tenant=a.tenant AND ticket=k;
 IF NOT FOUND OR c.state NOT IN ('pending','ready') OR c.submitted_by=a.person
 OR c.digest IS DISTINCT FROM expected OR (approve AND valid(c,site) IS NOT TRUE)
 THEN RETURN NULL; END IF;
 IF NOT approve THEN
   c.state:='rejected';
 ELSE
   INSERT INTO decisions VALUES(a.tenant,k,a.seat,a.principal,a.person,expected,true)
   ON CONFLICT DO NOTHING;
   IF NOT FOUND THEN RETURN NULL; END IF;
   IF (SELECT count(*) FROM decisions WHERE tenant=a.tenant AND ticket=k)=2 THEN c.state:='ready'; END IF;
 END IF;
 UPDATE cases SET state=c.state WHERE tenant=a.tenant AND ticket=k;
 INSERT INTO history(tenant,ticket,event,principal)
 VALUES(a.tenant,k,a.seat||CASE WHEN approve THEN ' approved' ELSE ' rejected' END,a.principal);
 RETURN c.state;
END $$;

-- This ledger IS the simulated provider. No network calls or real OAuth secrets.
CREATE FUNCTION b1.simulate(t uuid,k text,worker_region text,fault text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,b1 AS $$
DECLARE site installations; c cases; d decisions; votes int:=0; proof text;
BEGIN
 SELECT * INTO site FROM installations WHERE tenant=t AND worker=session_user FOR UPDATE;
 IF NOT FOUND OR worker_region IS DISTINCT FROM site.region OR worker_region<>'eu-west-1'
 OR fault IS NULL OR fault NOT IN ('none','renewal','lost','ambiguous') THEN RETURN NULL; END IF;
 SELECT * INTO c FROM cases WHERE tenant=t AND ticket=k;
 IF NOT FOUND OR c.state NOT IN ('ready','uncertain') THEN RETURN NULL; END IF;
 proof:='SIM-'||a1.fingerprint(jsonb_build_array(c.operation,c.digest));
 IF c.state='uncertain' THEN
   c.state:='manual';
   IF EXISTS(SELECT FROM assignments WHERE tenant=t AND ticket=k AND operation=c.operation
     AND destination=c.destination AND receipt=proof) THEN c.state:='recorded'; END IF;
 ELSE
   FOR d IN SELECT * FROM decisions WHERE tenant=t AND ticket=k LOOP
     PERFORM 1 FROM roster r JOIN bridge.memberships m USING(tenant,principal)
       WHERE r.tenant=t AND r.principal=d.principal AND r.person=d.person AND r.seat=d.seat
       AND r.active AND m.role=r.membership AND d.person<>c.submitted_by
       AND d.accepted AND d.digest=c.digest FOR SHARE OF r,m;
     IF FOUND THEN votes:=votes+1; END IF;
   END LOOP;
   IF votes<>2 OR valid(c,site) IS NOT TRUE OR NOT site.renewable THEN
     c.state:='manual';
   ELSIF site.valid_until<=clock_timestamp() THEN
     IF fault='renewal' THEN c.state:='manual';
     ELSE
       UPDATE installations SET valid_until=clock_timestamp()+interval '5 minutes' WHERE tenant=t;
       INSERT INTO history(tenant,ticket,event) VALUES(t,k,'simulated grant renewed');
     END IF;
   END IF;
   IF c.state='ready' THEN
     IF valid(c,site) IS NOT TRUE OR NOT EXISTS(SELECT FROM installations WHERE tenant=t
        AND valid_until>clock_timestamp()) THEN c.state:='manual';
     ELSE
       IF fault<>'ambiguous' THEN
         INSERT INTO assignments VALUES(t,k,c.operation,c.destination,proof);
       END IF;
       c.state:=CASE WHEN fault IN ('lost','ambiguous') THEN 'uncertain' ELSE 'recorded' END;
     END IF;
   END IF;
 END IF;
 UPDATE cases SET state=c.state WHERE tenant=t AND ticket=k;
 INSERT INTO history(tenant,ticket,event) VALUES(t,k,c.state);
 RETURN c.state;
END $$;

CREATE FUNCTION b1.purge(t uuid,worker_region text) RETURNS int
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,b1 AS $$
DECLARE n int;
BEGIN
 PERFORM FROM installations WHERE tenant=t AND worker=session_user AND region=worker_region AND region='eu-west-1' FOR UPDATE;
 IF NOT FOUND THEN RETURN NULL; END IF;
 DELETE FROM evidence WHERE tenant=t AND expires<=clock_timestamp();
 GET DIAGNOSTICS n=ROW_COUNT;
 IF n>0 THEN INSERT INTO history(tenant,event) VALUES(t,'expired evidence purged'); END IF;
 RETURN n;
END $$;

CREATE FUNCTION b1.dashboard() RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,b1 AS $$
DECLARE a roster:=actor(); site installations;
BEGIN
 IF a.tenant IS NULL THEN RETURN NULL; END IF;
 SELECT * INTO STRICT site FROM installations WHERE tenant=a.tenant;
 RETURN jsonb_build_object('role',a.seat,'admin',a.enroll,'region',site.region,'revision',site.revision,
 'config',CASE WHEN a.enroll THEN (SELECT spec FROM profiles WHERE tenant=a.tenant AND revision=site.revision) END,
 'changes', CASE WHEN a.enroll OR a.seat='auditor' THEN
 (SELECT jsonb_agg(h.event ORDER BY id) FROM history h WHERE tenant=a.tenant AND ticket IS NULL) END,
 'queue',coalesce((SELECT jsonb_agg(jsonb_build_object(
   'ticket',c.ticket,'state',c.state,'revision',c.revision,'digest',c.digest,'destination',c.destination,
   'operation',c.operation,'expires',c.expires,'playbook',p.spec->>'playbook',
   'facts',CASE WHEN NOT e.revoked AND e.expires>clock_timestamp() AND site.region=p.spec->>'region'
     AND site.enabled AND a.seat<>'admin' THEN e.facts END,
   'approvals',(SELECT jsonb_agg(d.seat ORDER BY d.seat) FROM decisions d WHERE d.tenant=c.tenant AND d.ticket=c.ticket),
   'audit',(SELECT jsonb_agg(jsonb_build_object('at',at,'event',event,'actor',
       CASE WHEN a.seat='auditor' THEN principal END) ORDER BY id)
      FROM history h WHERE h.tenant=c.tenant AND h.ticket=c.ticket),
   'receipt',CASE WHEN c.state='recorded' THEN s.receipt END)
   ORDER BY c.expires DESC,c.ticket)
   FROM cases c JOIN profiles p USING(tenant,revision)
   LEFT JOIN evidence e USING(tenant,ticket) LEFT JOIN assignments s USING(tenant,ticket)
   WHERE c.tenant=a.tenant),'[]'::jsonb));
END $$;

CREATE FUNCTION b1.work(worker_region text) RETURNS TABLE(customer uuid, incident text)
LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,b1 AS $$
 SELECT i.tenant,c.ticket FROM installations i LEFT JOIN cases c
 ON c.tenant=i.tenant AND c.state IN ('ready','uncertain')
 WHERE i.worker=session_user AND i.region=worker_region AND i.region='eu-west-1'
 ORDER BY c.expires,c.ticket LIMIT 32
$$;

REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA b1 FROM PUBLIC;
GRANT EXECUTE ON FUNCTION b1.work(text) TO db_dispatch;
GRANT EXECUTE ON FUNCTION b1.dashboard(),b1.configure(jsonb,int,text),
 b1.intake(text,text,timestamptz,text,text),b1.decide(text,text,boolean) TO db_api;
GRANT EXECUTE ON FUNCTION b1.simulate(uuid,text,text,text),b1.purge(uuid,text) TO db_dispatch;
RESET ROLE;
