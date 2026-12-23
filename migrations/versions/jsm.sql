ALTER TABLE bridge.targets ADD cloud uuid, ADD issue text, ADD ticket text, ADD account text,
 ADD CHECK(num_nonnulls(cloud,issue,ticket,account) IN (0,4)
 AND issue ~ '^[1-9][0-9]{0,18}$' AND ticket ~ '^[A-Z][A-Z0-9]{0,30}-[1-9][0-9]{0,12}$'
 AND length(account) BETWEEN 1 AND 128);

CREATE TABLE a1.remote(
 tenant uuid, operation uuid, PRIMARY KEY(tenant,operation),
 FOREIGN KEY(tenant,operation) REFERENCES a1.outbox,
 posted_possible boolean NOT NULL DEFAULT false,
 epoch int NOT NULL DEFAULT 0, due timestamptz NOT NULL DEFAULT clock_timestamp(),
 fault text, reference text, CHECK(epoch BETWEEN 0 AND 4));
ALTER TABLE a1.remote ENABLE ROW LEVEL SECURITY;
ALTER TABLE a1.remote FORCE ROW LEVEL SECURITY;
GRANT SELECT,INSERT,UPDATE ON a1.remote TO db_flow;
CREATE POLICY internal ON a1.remote TO db_flow USING(true) WITH CHECK(true);
GRANT SELECT ON a1.remote TO db_api;
CREATE POLICY viewer ON a1.remote FOR SELECT TO db_api USING(
 tenant=(SELECT tenant FROM bridge.identity() WHERE role IN ('lead','manager','reader')));

SET LOCAL ROLE db_flow;
SET LOCAL search_path=pg_catalog,a1,bridge;
-- The legacy destination is the logical checkout alias. Only the administrator
-- mapping supplies the external address. Each revision gets a fresh marker.
CREATE FUNCTION a1.route() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,bridge AS $$
DECLARE x targets;
BEGIN
 SELECT * INTO STRICT x FROM targets WHERE tenant=NEW.tenant AND service='checkout' FOR SHARE;
 IF x.cloud IS NOT NULL THEN
  IF position('[DeployBridge:' in NEW.action->>'body')>0 THEN RAISE EXCEPTION 'reserved marker'; END IF;
  NEW.action:=NEW.action||jsonb_build_object('schema',2,'public',false,'operation',gen_random_uuid(),
    'jsm',jsonb_build_object('cloud',x.cloud,'issue',x.issue,'ticket',x.ticket,'account',x.account));
 END IF;
 RETURN NEW;
END $$;
CREATE FUNCTION a1.marker() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,a1 AS $$
BEGIN
 SELECT coalesce((action->>'operation')::uuid,NEW.operation) INTO STRICT NEW.operation
 FROM proposals WHERE tenant=NEW.tenant AND incident=NEW.incident AND version=NEW.version;
 RETURN NEW;
END $$;

CREATE FUNCTION a1.allowed(t uuid,i uuid,v int) RETURNS boolean LANGUAGE plpgsql
 SET search_path=pg_catalog,a1,bridge AS $$
BEGIN
 PERFORM 1 FROM proposals p JOIN decisions d USING(tenant,incident,version,digest)
 JOIN outbox o USING(tenant,incident,version)
 JOIN memberships m ON m.tenant=d.tenant AND m.principal=d.actor
 JOIN targets x ON x.tenant=p.tenant AND x.service='checkout'
 WHERE p.tenant=t AND p.incident=i AND p.version=v AND p.expires>clock_timestamp()
 AND d.verdict='approve' AND m.role='lead' AND d.actor IS DISTINCT FROM p.author
 AND NOT EXISTS(SELECT FROM sources s WHERE s.tenant=t AND s.principal=d.actor)
 AND p.action->'public'='false'::jsonb AND p.action->>'operation'=o.operation::text
 AND p.action->'jsm'=jsonb_build_object('cloud',x.cloud,'issue',x.issue,'ticket',x.ticket,'account',x.account)
 FOR SHARE OF m,x;
 RETURN FOUND AND eligible(t,i);
END $$;

ALTER FUNCTION a1.advance(uuid,uuid,int,uuid,text,jsonb) RENAME TO advance_0007;
ALTER FUNCTION a1.take() RENAME TO take_0007;
REVOKE EXECUTE ON FUNCTION a1.advance_0007(uuid,uuid,int,uuid,text,jsonb),a1.take_0007() FROM db_dispatch;

CREATE FUNCTION a1.advance(t uuid,i uuid,v int,k uuid,cmd text,snap jsonb) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,a1 AS $$
DECLARE f flows; p proposals; outcome text;
BEGIN
 SELECT * INTO STRICT f FROM flows WHERE tenant=t AND incident=i AND version=v FOR UPDATE;
 SELECT * INTO STRICT p FROM proposals WHERE tenant=t AND incident=i AND version=v;
 IF NOT (p.action ? 'jsm') OR cmd IN ('expire','reject') THEN
  RETURN advance_0007(t,i,v,k,cmd,snap);
 END IF;
 IF cmd IS DISTINCT FROM 'send' OR f.state<>'approved' OR NOT EXISTS(
  SELECT FROM outbox WHERE tenant=t AND operation=k AND incident=i AND version=v AND state='pending')
 THEN RAISE EXCEPTION 'invalid transition'; END IF;
 IF allowed(t,i,v) THEN
  INSERT INTO remote(tenant,operation) VALUES(t,k);
  outcome:='uncertain';
 ELSIF p.expires<=clock_timestamp() THEN outcome:='expired';
 ELSE outcome:='blocked'; END IF;
 UPDATE outbox SET state=CASE WHEN outcome='uncertain' THEN 'uncertain' ELSE 'blocked' END
 WHERE tenant=t AND operation=k;
 UPDATE flows SET state=outcome WHERE tenant=t AND incident=i;
 INSERT INTO checkpoints VALUES(t,i,outcome,jsonb_set(snap,'{phase}',to_jsonb(outcome)));
 RETURN outcome;
END $$;

CREATE FUNCTION a1.take() RETURNS TABLE(t uuid,i uuid,v int,step text,op uuid,snap jsonb)
 LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,a1 AS $$
 SELECT f.tenant,f.incident,f.version,f.state,o.operation,c.snapshot FROM flows f
 JOIN proposals p USING(tenant,incident,version)
 LEFT JOIN outbox o USING(tenant,incident,version)
 LEFT JOIN checkpoints c ON c.tenant=f.tenant AND c.incident=f.incident AND c.phase='waiting'
 WHERE f.state IN ('approved','rejecting') OR (f.state='uncertain' AND NOT (p.action ? 'jsm'))
 OR (f.state='waiting' AND p.expires<=clock_timestamp())
 ORDER BY f.failures,(f.state='uncertain') DESC,p.expires,f.incident
 LIMIT 1 FOR UPDATE OF f SKIP LOCKED
$$;

CREATE FUNCTION a1.claim_remote(scope_t uuid,scope_k uuid) RETURNS TABLE(t uuid,k uuid,e int,lookup boolean,payload jsonb,hash text)
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,a1 AS $$
DECLARE r record;
BEGIN
 SELECT a.*,o.incident,p.action,p.digest INTO r FROM remote a JOIN outbox o USING(tenant,operation)
 JOIN flows f USING(tenant,incident,version) JOIN proposals p USING(tenant,incident,version)
 WHERE a.tenant=scope_t AND a.operation=scope_k AND f.state='uncertain' AND o.state='uncertain' AND a.due<=clock_timestamp()
 ORDER BY a.due LIMIT 1 FOR UPDATE OF f,a SKIP LOCKED;
 IF NOT FOUND THEN RETURN; END IF;
 IF r.epoch>=4 THEN
  UPDATE flows SET state='manual_review' WHERE tenant=r.tenant AND incident=r.incident;
  RETURN;
 END IF;
 UPDATE remote SET epoch=epoch+1,due=clock_timestamp()+interval '90 seconds'
 WHERE tenant=r.tenant AND operation=r.operation;
 RETURN QUERY SELECT r.tenant,r.operation,r.epoch+1,r.posted_possible,r.action,r.digest;
END $$;

-- Once this commits even a crash before the socket opens permits only reads.
CREATE FUNCTION a1.begin_post(t uuid,k uuid,e int) RETURNS boolean LANGUAGE plpgsql
 SECURITY DEFINER SET search_path=pg_catalog,a1 AS $$
DECLARE f flows;
BEGIN
 SELECT x.* INTO f FROM flows x JOIN outbox o USING(tenant,incident,version)
 WHERE x.tenant=t AND o.operation=k AND x.state='uncertain' AND o.state='uncertain' FOR UPDATE OF x;
 IF NOT FOUND OR NOT allowed(t,f.incident,f.version) THEN RETURN false; END IF;
 UPDATE remote SET posted_possible=true,due=clock_timestamp()+interval '90 seconds'
 WHERE tenant=t AND operation=k AND epoch=e AND NOT posted_possible AND due>clock_timestamp();
 RETURN FOUND;
END $$;

CREATE FUNCTION a1.finish_remote(t uuid,k uuid,e int,code text,delay int,cid text) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,a1 AS $$
DECLARE f flows; sent boolean; outcome text;
BEGIN
 SELECT x.* INTO STRICT f FROM flows x JOIN outbox o USING(tenant,incident,version)
 WHERE x.tenant=t AND o.operation=k AND x.state='uncertain' AND o.state='uncertain' FOR UPDATE OF x;
 SELECT posted_possible INTO STRICT sent FROM remote WHERE tenant=t AND operation=k AND epoch=e
 AND due>clock_timestamp() FOR UPDATE;
 IF code='verified' AND sent AND cid ~ '^[1-9][0-9]{0,18}$' THEN
  UPDATE remote SET reference='jsm/'||cid,fault=NULL WHERE tenant=t AND operation=k;
  UPDATE outbox SET state='confirmed' WHERE tenant=t AND operation=k;
  outcome:='completed';
 ELSIF code IN ('auth','denied','ambiguous','rate','transport','unknown','invalid') THEN
  UPDATE remote SET fault=code,due=clock_timestamp()+make_interval(secs=>greatest(1,least(delay,3600)))
  WHERE tenant=t AND operation=k;
  IF code IN ('rate','transport','unknown') AND e<4 AND delay BETWEEN 1 AND 3600 THEN RETURN 'retry'; END IF;
  outcome:='manual_review';
 ELSE RAISE EXCEPTION 'invalid result'; END IF;
 UPDATE flows SET state=outcome WHERE tenant=t AND incident=f.incident;
 INSERT INTO checkpoints VALUES(t,f.incident,outcome,jsonb_build_object('phase',outcome,'operation',k));
 RETURN outcome;
END $$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA a1 FROM PUBLIC;
GRANT EXECUTE ON FUNCTION a1.advance(uuid,uuid,int,uuid,text,jsonb),a1.take(),a1.claim_remote(uuid,uuid),
 a1.begin_post(uuid,uuid,int),a1.finish_remote(uuid,uuid,int,text,int,text) TO db_dispatch;
RESET ROLE;
RESET search_path;
CREATE TRIGGER route BEFORE INSERT ON a1.proposals FOR EACH ROW EXECUTE FUNCTION a1.route();
CREATE TRIGGER marker BEFORE INSERT ON a1.outbox FOR EACH ROW EXECUTE FUNCTION a1.marker();
