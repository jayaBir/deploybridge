SET LOCAL search_path TO bridge,pg_catalog;
CREATE FUNCTION job_event(j jobs, kind text) RETURNS void LANGUAGE sql AS $$
 INSERT INTO bridge.audit(tenant,incident,job,correlation,event) VALUES(j.tenant,j.incident,j.id,j.correlation,kind) $$;
REVOKE ALL ON FUNCTION job_event(jobs,text) FROM PUBLIC;
CREATE FUNCTION claim(worker uuid) RETURNS TABLE(tenant_id uuid,job_id uuid,lease_epoch bigint)
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,bridge AS $$
DECLARE j jobs;
BEGIN
 SELECT * INTO j FROM jobs WHERE (state IN ('pending','retry') AND due<=clock_timestamp()) OR
 (state='running' AND expires<=clock_timestamp()) ORDER BY due,id LIMIT 1 FOR UPDATE SKIP LOCKED;
 IF NOT FOUND THEN RETURN; END IF;
 IF j.state='running' THEN
 UPDATE jobs SET state=CASE WHEN attempt>=5 THEN 'failed' ELSE 'retry' END,owner=NULL,expires=NULL,
 due=clock_timestamp()+make_interval(secs=>power(2,j.attempt)::int)
 WHERE tenant=j.tenant AND id=j.id RETURNING * INTO j;
 PERFORM job_event(j,CASE WHEN j.state='failed' THEN 'job_failed' ELSE 'job_retry' END);
 RETURN;
 END IF;
 UPDATE jobs SET state='running',attempt=attempt+1,epoch=epoch+1,owner=worker,expires=clock_timestamp()+interval '60 seconds'
 WHERE tenant=j.tenant AND id=j.id RETURNING * INTO j;
 PERFORM job_event(j,'job_claim');
 RETURN QUERY SELECT j.tenant,j.id,j.epoch;
END $$;
CREATE FUNCTION transition(t uuid,k uuid,w uuid,e bigint,action text) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,bridge AS $$
DECLARE j jobs;
BEGIN
 SELECT * INTO j FROM jobs WHERE tenant=t AND id=k AND owner=w AND epoch=e AND state='running'
 FOR UPDATE;
 IF NOT FOUND OR j.expires<=clock_timestamp() THEN RETURN false; END IF;
 IF action='renew' THEN
 UPDATE jobs SET expires=clock_timestamp()+interval '60 seconds' WHERE tenant=t AND id=k;
 RETURN true;
 END IF;
 IF action NOT IN ('complete','retry') OR action IS NULL THEN RETURN false; END IF;
 UPDATE jobs SET state=CASE WHEN action='complete' THEN 'succeeded' WHEN attempt>=5 THEN 'failed' ELSE 'retry' END,
 owner=NULL,expires=NULL,due=clock_timestamp()+make_interval(secs=>power(2,j.attempt)::int),
 result=CASE WHEN action='complete' THEN 'Simulated investigation completed' END
 WHERE tenant=t AND id=k RETURNING * INTO j;
 PERFORM job_event(j,CASE j.state WHEN 'succeeded' THEN 'job_completion' WHEN 'retry' THEN 'job_retry' ELSE 'job_failed' END);
 RETURN true;
END $$;
REVOKE ALL ON FUNCTION claim(uuid),transition(uuid,uuid,uuid,bigint,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION claim(uuid),transition(uuid,uuid,uuid,bigint,text) TO db_worker;
GRANT USAGE ON SCHEMA bridge TO db_queue;
GRANT SELECT,UPDATE ON jobs TO db_queue;
GRANT INSERT ON audit TO db_queue;
CREATE POLICY scheduler_jobs ON jobs TO db_queue USING(true) WITH CHECK(true);
CREATE POLICY scheduler_audit ON audit FOR INSERT TO db_queue WITH CHECK(true);
-- PostgreSQL checks the target owner's CREATE privilege for non-superuser transfers.
GRANT CREATE ON SCHEMA bridge TO db_queue;
ALTER FUNCTION job_event(jobs,text) OWNER TO db_queue;
ALTER FUNCTION claim(uuid) OWNER TO db_queue;
ALTER FUNCTION transition(uuid,uuid,uuid,bigint,text) OWNER TO db_queue;
REVOKE CREATE ON SCHEMA bridge FROM db_queue;
RESET search_path;
