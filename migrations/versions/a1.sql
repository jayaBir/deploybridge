CREATE SCHEMA a1 AUTHORIZATION db_flow;
REVOKE ALL ON SCHEMA a1 FROM PUBLIC;
GRANT USAGE ON SCHEMA a1 TO db_api,db_worker,db_dispatch;
GRANT USAGE ON SCHEMA bridge TO db_flow,db_dispatch;
ALTER TABLE bridge.memberships DROP CONSTRAINT memberships_role_check,
 ADD CHECK (role IN ('source','reader','manager','lead'));
CREATE TABLE bridge.targets(tenant uuid REFERENCES bridge.tenants, service text CHECK(service='checkout'),
 destination text NOT NULL CHECK(destination='MEADOW-1'),PRIMARY KEY(tenant,service));
ALTER TABLE bridge.targets ENABLE ROW LEVEL SECURITY;
ALTER TABLE bridge.targets FORCE ROW LEVEL SECURITY;
GRANT SELECT ON bridge.targets,bridge.findings,bridge.citations,bridge.documents,bridge.chunks,
 bridge.incidents,bridge.sources TO db_flow;
GRANT SELECT(tenant,principal,role) ON bridge.memberships TO db_flow;
GRANT UPDATE(current_version) ON bridge.documents TO db_flow;
GRANT UPDATE(role) ON bridge.memberships TO db_flow;
GRANT UPDATE(destination) ON bridge.targets TO db_flow;
GRANT EXECUTE ON FUNCTION bridge.identity(),bridge.claim_scope() TO db_flow;
CREATE POLICY flow_targets ON bridge.targets FOR SELECT TO db_flow USING(true);
CREATE POLICY flow_findings ON bridge.findings FOR SELECT TO db_flow USING(true);
CREATE POLICY flow_docs ON bridge.documents FOR SELECT TO db_flow USING(true);
CREATE POLICY flow_citations ON bridge.citations FOR SELECT TO db_flow USING(true);
CREATE POLICY flow_chunks ON bridge.chunks FOR SELECT TO db_flow USING(true);
CREATE POLICY flow_incidents ON bridge.incidents FOR SELECT TO db_flow USING(true);
CREATE TABLE a1.flows(
 tenant uuid,incident uuid,version int NOT NULL DEFAULT 1 CHECK(version>0),
 state text NOT NULL CHECK(state IN ('needs_evidence','manual_review','waiting','approved','rejecting','rejected','uncertain','completed','expired','blocked')),
 PRIMARY KEY(tenant,incident), FOREIGN KEY(tenant,incident) REFERENCES bridge.findings);
CREATE TABLE a1.checkpoints(tenant uuid,incident uuid,phase text, snapshot jsonb NOT NULL CHECK(jsonb_typeof(snapshot)='object'),
 PRIMARY KEY(tenant,incident,phase),FOREIGN KEY(tenant,incident) REFERENCES a1.flows);
CREATE FUNCTION a1.fingerprint(value jsonb) RETURNS text LANGUAGE sql IMMUTABLE STRICT
 SET search_path=pg_catalog AS $$ SELECT encode(sha256(convert_to(value::text,'UTF8')),'hex') $$;
CREATE TABLE a1.proposals(
 tenant uuid,incident uuid,version int CHECK(version>0),author uuid,
 expires timestamptz NOT NULL,action jsonb NOT NULL,
 digest text GENERATED ALWAYS AS (a1.fingerprint(action)) STORED,
 PRIMARY KEY(tenant,incident,version), UNIQUE(tenant,incident,version,digest),
 FOREIGN KEY(tenant,incident) REFERENCES a1.flows,
 FOREIGN KEY(tenant,author) REFERENCES bridge.memberships,
 CHECK(action->>'destination'='MEADOW-1' AND action->>'kind'='internal_comment'));
CREATE TABLE a1.decisions(
 tenant uuid,incident uuid,version int,digest text NOT NULL,actor uuid NOT NULL,
 verdict text NOT NULL CHECK(verdict IN ('approve','reject')), reason text NOT NULL CHECK(length(trim(reason)) BETWEEN 1 AND 500),
 created timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(tenant,incident,version), UNIQUE(tenant,incident,version,verdict),
 FOREIGN KEY(tenant,incident,version,digest) REFERENCES a1.proposals(tenant,incident,version,digest),
 FOREIGN KEY(tenant,actor) REFERENCES bridge.memberships);
CREATE TABLE a1.outbox(
 tenant uuid,incident uuid,version int,verdict text NOT NULL DEFAULT 'approve' CHECK(verdict='approve'),
 operation uuid NOT NULL DEFAULT gen_random_uuid(),state text NOT NULL DEFAULT 'pending'
 CHECK(state IN ('pending','cancelled','uncertain','confirmed','blocked')),
 PRIMARY KEY(tenant,operation), UNIQUE(operation), UNIQUE(tenant,incident,version),
 FOREIGN KEY(tenant,incident,version,verdict) REFERENCES a1.decisions(tenant,incident,version,verdict));
CREATE TABLE a1.comments(tenant uuid,operation uuid,body text NOT NULL,destination text NOT NULL CHECK(destination='MEADOW-1'),
 PRIMARY KEY(tenant,operation),FOREIGN KEY(tenant,operation) REFERENCES a1.outbox);
CREATE TABLE a1.receipts(tenant uuid,operation uuid,reference text NOT NULL,created timestamptz DEFAULT clock_timestamp(),
 PRIMARY KEY(tenant,operation),FOREIGN KEY(tenant,operation) REFERENCES a1.comments);
CREATE TABLE a1.history(tenant uuid,incident uuid,seq bigint GENERATED ALWAYS AS IDENTITY,
 version int NOT NULL,state text NOT NULL,created timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(tenant,incident,seq),FOREIGN KEY(tenant,incident) REFERENCES a1.flows);
DO $$ DECLARE n text; BEGIN
 FOREACH n IN ARRAY ARRAY['flows','checkpoints','proposals','decisions','outbox','comments','receipts','history'] LOOP
  EXECUTE format('ALTER TABLE a1.%I ENABLE ROW LEVEL SECURITY',n);
  EXECUTE format('ALTER TABLE a1.%I FORCE ROW LEVEL SECURITY',n);
  EXECUTE format('GRANT SELECT, INSERT ON a1.%I TO db_flow',n);
  EXECUTE format('CREATE POLICY internal ON a1.%I TO db_flow USING(true) WITH CHECK(true)',n);
  IF n NOT IN ('checkpoints','comments') THEN
   EXECUTE format('GRANT SELECT ON a1.%I TO db_api',n);
   EXECUTE format('CREATE POLICY viewer ON a1.%I FOR SELECT TO db_api USING(tenant=(SELECT tenant FROM bridge.identity() WHERE role IN (''lead'',''manager'',''reader'')))',n);
  END IF;
 END LOOP;
END $$;
CREATE POLICY visible ON a1.proposals AS RESTRICTIVE FOR SELECT TO db_api USING(
 EXISTS(SELECT FROM bridge.findings f WHERE f.tenant=proposals.tenant AND f.incident=proposals.incident));
GRANT UPDATE ON a1.flows,a1.outbox TO db_flow;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA a1 TO db_flow;
CREATE POLICY lock_docs ON bridge.documents FOR UPDATE TO db_flow USING(true) WITH CHECK(false);
CREATE POLICY lock_targets ON bridge.targets FOR UPDATE TO db_flow USING(true) WITH CHECK(false);
SET LOCAL ROLE db_flow;
SET LOCAL search_path=pg_catalog,a1,bridge;
CREATE FUNCTION a1.track() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,a1 AS $$
BEGIN
 INSERT INTO history(tenant,incident,version,state) VALUES(NEW.tenant,NEW.incident,NEW.version,NEW.state);
 RETURN NEW;
END $$;

CREATE FUNCTION a1.eligible(t uuid,i uuid) RETURNS boolean LANGUAGE plpgsql SET search_path=pg_catalog,a1,bridge AS $$
DECLARE n int;
BEGIN
 PERFORM 1 FROM targets x JOIN incidents r USING(tenant) WHERE x.tenant=t AND r.id=i
 AND r.payload->>'service'=x.service FOR SHARE OF x;
 IF NOT FOUND THEN RETURN false; END IF;
 PERFORM 1 FROM citations c JOIN chunks k ON k.tenant=c.tenant AND k.id=c.chunk
 JOIN documents d ON d.tenant=k.tenant AND d.id=k.document AND d.current_version=k.version
 WHERE c.tenant=t AND c.incident=i AND d.acl='tenant' AND d.service='checkout' FOR SHARE OF d;
 GET DIAGNOSTICS n=ROW_COUNT;
 RETURN n>0 AND EXISTS(SELECT FROM findings f WHERE f.tenant=t AND f.incident=i
 AND f.data->'insufficient'='false'::jsonb AND jsonb_array_length(f.data->'citations')=n
 AND ARRAY(SELECT value FROM jsonb_array_elements_text(f.data->'citations') ORDER BY value)
 =ARRAY(SELECT chunk::text FROM citations WHERE tenant=t AND incident=i ORDER BY chunk::text));
END $$;

CREATE FUNCTION a1.propose(t uuid,i uuid,v int,editor uuid,body text) RETURNS void
 LANGUAGE plpgsql SET search_path=pg_catalog,a1,bridge SET timezone='UTC' AS $$
DECLARE deadline timestamptz:=date_trunc('second',clock_timestamp())+interval '30 minutes';
BEGIN
 INSERT INTO proposals(tenant,incident,version,author,expires,action)
 VALUES(t,i,v,editor,deadline,jsonb_build_object('kind','internal_comment','destination','MEADOW-1',
 'schema',1,'incident',i,'version',v,'expires',deadline,'body',body));
END $$;

CREATE FUNCTION a1.mapped() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,bridge AS $$
 SELECT EXISTS(SELECT FROM bridge.claim_scope() c JOIN targets x ON x.tenant=c.t
 JOIN incidents r ON r.tenant=c.t AND r.id=c.i AND r.payload->>'service'=x.service)
$$;
CREATE FUNCTION a1.start_flow(t uuid,i uuid,phase text,snap jsonb,body text) RETURNS void
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,a1,bridge AS $$
BEGIN
 IF NOT EXISTS(SELECT FROM bridge.claim_scope() WHERE claim_scope.t=$1 AND claim_scope.i=$2)
 OR phase IS NULL OR phase NOT IN ('waiting','needs_evidence','manual_review') THEN RAISE EXCEPTION 'invalid claim'; END IF;
 INSERT INTO flows(tenant,incident,state) VALUES(t,i,phase);
 INSERT INTO checkpoints VALUES(t,i,phase,snap);
 IF phase='waiting' THEN
  IF body IS NULL OR length(body) NOT BETWEEN 1 AND 4096 OR NOT eligible(t,i) THEN RAISE EXCEPTION 'unsafe proposal'; END IF;
  PERFORM propose(t,i,1,NULL,body);
 END IF;
END $$;

CREATE FUNCTION a1.review(i uuid,v int,hash text,payload jsonb,choice text,note text) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,a1,bridge AS $$
DECLARE u record; f flows; p proposals; d decisions;
BEGIN
 SELECT * INTO u FROM bridge.identity();
 IF u.role IS DISTINCT FROM (CASE WHEN choice='revise' THEN 'manager' ELSE 'lead' END)
 OR EXISTS(SELECT FROM sources WHERE tenant=u.tenant AND principal=u.principal) THEN RETURN 'denied'; END IF;
 SELECT * INTO f FROM flows WHERE tenant=u.tenant AND incident=i FOR UPDATE;
 IF NOT FOUND THEN RETURN 'missing'; END IF;
 SELECT * INTO p FROM proposals WHERE tenant=f.tenant AND incident=i AND version=f.version;
 IF NOT FOUND OR (v,hash,payload) IS DISTINCT FROM (p.version,p.digest,p.action)
 OR fingerprint(payload) IS DISTINCT FROM hash THEN RETURN 'stale'; END IF;
 IF choice<>'revise' AND u.principal=p.author THEN RETURN 'denied'; END IF;
 PERFORM 1 FROM memberships WHERE tenant=f.tenant AND principal=u.principal AND role=u.role FOR SHARE;
 IF NOT FOUND OR NOT eligible(f.tenant,i) THEN RETURN 'denied'; END IF;
 IF choice='revise' THEN
  IF f.state NOT IN ('waiting','approved') OR note IS NULL OR note NOT IN ('Review requested','Escalate for review') THEN RETURN 'conflict'; END IF;
  UPDATE outbox SET state='cancelled' WHERE tenant=f.tenant AND incident=i AND version=v AND state='pending';
  PERFORM propose(f.tenant,i,v+1,u.principal,split_part(p.action->>'body',E'\nReviewer: ',1)||E'\nReviewer: '||note);
  UPDATE flows SET version=v+1,state='waiting' WHERE tenant=f.tenant AND incident=i;
  RETURN 'revised';
 END IF;
 SELECT * INTO d FROM decisions WHERE tenant=f.tenant AND incident=i AND version=v;
 IF FOUND THEN
  IF (d.actor,d.verdict,d.reason)=(u.principal,choice,note) THEN RETURN 'replay'; END IF;
  RETURN 'conflict';
 END IF;
 IF f.state<>'waiting' OR choice NOT IN ('approve','reject') THEN RETURN 'conflict'; END IF;
 IF p.expires<=clock_timestamp() THEN RETURN 'expired'; END IF;
 INSERT INTO decisions(tenant,incident,version,digest,actor,verdict,reason) VALUES(f.tenant,i,v,hash,u.principal,choice,note);
 IF choice='approve' THEN
  INSERT INTO outbox(tenant,incident,version) VALUES(f.tenant,i,v);
 END IF;
 UPDATE flows SET state=CASE WHEN choice='approve' THEN 'approved' ELSE 'rejecting' END
 WHERE tenant=f.tenant AND incident=i;
 RETURN 'recorded';
END $$;

CREATE FUNCTION a1.take() RETURNS TABLE(t uuid,i uuid,v int,step text,op uuid,snap jsonb)
 LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,a1 AS $$
 SELECT f.tenant,f.incident,f.version,f.state,o.operation,c.snapshot FROM flows f
 JOIN checkpoints c USING(tenant,incident)
 LEFT JOIN outbox o USING(tenant,incident,version)
 JOIN proposals p USING(tenant,incident,version)
 WHERE c.phase='waiting' AND (f.state IN ('approved','rejecting','uncertain')
 OR (f.state='waiting' AND p.expires<=clock_timestamp()))
 ORDER BY (f.state='uncertain') DESC,p.expires LIMIT 1 FOR UPDATE OF f SKIP LOCKED
$$;

CREATE FUNCTION a1.advance(t uuid,i uuid,v int,k uuid,cmd text,snap jsonb) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,a1,bridge AS $$
DECLARE f flows; p proposals; o outbox; next_state text;
BEGIN
 SELECT * INTO f FROM flows WHERE tenant=t AND incident=i AND version=v FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'stale workflow'; END IF;
 SELECT * INTO STRICT p FROM proposals WHERE tenant=t AND incident=i AND version=v;
 SELECT * INTO o FROM outbox WHERE tenant=t AND incident=i AND version=v FOR UPDATE;
 IF o.operation IS DISTINCT FROM k THEN RAISE EXCEPTION 'wrong operation'; END IF;
 IF cmd='reject' AND f.state='rejecting' AND EXISTS(SELECT FROM decisions WHERE tenant=t AND incident=i AND version=v AND verdict='reject') THEN
  next_state:='rejected';
 ELSIF cmd='expire' AND f.state='waiting' AND p.expires<=clock_timestamp() THEN
  next_state:='expired';
 ELSIF cmd='send' AND f.state='approved' AND o.state='pending' THEN
  PERFORM 1 FROM decisions d JOIN memberships m ON m.tenant=d.tenant AND m.principal=d.actor
   WHERE d.tenant=t AND d.incident=i AND d.version=v AND d.verdict='approve'
   AND m.role='lead' AND d.actor IS DISTINCT FROM p.author AND d.digest=p.digest
   AND NOT EXISTS(SELECT FROM sources s WHERE s.tenant=t AND s.principal=d.actor)
   FOR SHARE OF m;
  IF NOT FOUND OR NOT eligible(t,i) THEN next_state:='blocked';
  ELSIF p.expires<=clock_timestamp() THEN next_state:='expired';
  ELSE
   INSERT INTO comments VALUES(t,k,p.action->>'body',p.action->>'destination');
   next_state:='uncertain';
  END IF;
  UPDATE outbox SET state=CASE WHEN next_state='uncertain' THEN 'uncertain' ELSE 'blocked' END WHERE tenant=t AND operation=k;
 ELSIF cmd='confirm' AND f.state='uncertain' AND o.state='uncertain' THEN
  IF EXISTS(SELECT FROM comments WHERE tenant=t AND operation=k AND body=p.action->>'body' AND destination=p.action->>'destination') THEN
   INSERT INTO receipts(tenant,operation,reference) VALUES(t,k,'recording/'||k::text);
   UPDATE outbox SET state='confirmed' WHERE tenant=t AND operation=k;
   next_state:='completed';
  ELSE next_state:='manual_review'; END IF;
 ELSE RAISE EXCEPTION 'invalid dispatch transition'; END IF;
 UPDATE flows SET state=next_state WHERE tenant=t AND incident=i;
 INSERT INTO checkpoints VALUES(t,i,next_state,jsonb_set(snap,'{phase}',to_jsonb(next_state)));
 RETURN next_state;
END $$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA a1 FROM PUBLIC;
GRANT EXECUTE ON FUNCTION a1.mapped(),a1.start_flow(uuid,uuid,text,jsonb,text) TO db_worker;
GRANT EXECUTE ON FUNCTION a1.review(uuid,int,text,jsonb,text,text) TO db_api;
GRANT EXECUTE ON FUNCTION a1.take(),a1.advance(uuid,uuid,int,uuid,text,jsonb) TO db_dispatch;
RESET ROLE;
RESET search_path;
REVOKE ALL ON FUNCTION a1.fingerprint(jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION a1.fingerprint(jsonb) TO db_flow;
CREATE TRIGGER flow_history AFTER INSERT OR UPDATE ON a1.flows FOR EACH ROW EXECUTE FUNCTION a1.track();
