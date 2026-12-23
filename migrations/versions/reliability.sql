ALTER TABLE a1.flows
 ADD COLUMN failures smallint NOT NULL DEFAULT 0 CHECK(failures BETWEEN 0 AND 2),
 ADD COLUMN fault text CHECK(fault IN ('invalid_checkpoint','dispatch_failure'));

SET LOCAL ROLE db_flow;
SET LOCAL search_path=pg_catalog,a1,bridge;

-- Preserve the original grants only on the new entry points.
ALTER FUNCTION a1.take() RENAME TO take_0006;
ALTER FUNCTION a1.review(uuid,int,text,jsonb,text,text) RENAME TO review_0006;
ALTER FUNCTION a1.eligible(uuid,uuid) RENAME TO eligible_0006;
REVOKE EXECUTE ON FUNCTION a1.take_0006() FROM db_dispatch;
REVOKE EXECUTE ON FUNCTION a1.review_0006(uuid,int,text,jsonb,text,text) FROM db_api;

-- Reconstruct the recording template from the same transaction's finding.
-- Only exact log quotes or the fixed fixture heading can be a summary.
CREATE FUNCTION a1.matches_finding(t uuid,i uuid,v int,body text) RETURNS boolean
 LANGUAGE plpgsql SET search_path=pg_catalog,a1,bridge AS $$
DECLARE f jsonb; observations text; hypotheses jsonb; refs jsonb; expected text;
BEGIN
 SELECT data INTO STRICT f FROM findings WHERE tenant=t AND incident=i;
 SELECT string_agg(k.body,' ' ORDER BY n) FILTER (WHERE d.kind='log'),
        coalesce(jsonb_agg(k.body ORDER BY n) FILTER (WHERE d.kind='runbook'),'[]'::jsonb),
        jsonb_agg(c.chunk::text ORDER BY n)
 INTO observations,hypotheses,refs
 FROM jsonb_array_elements(f->'claims') WITH ORDINALITY AS claim(x,n)
 JOIN citations c ON c.tenant=t AND c.incident=i AND c.chunk::text=x->>'citation'
 JOIN chunks k ON k.tenant=t AND k.id=c.chunk AND k.body=x->>'quote'
 JOIN documents d ON d.tenant=t AND d.id=k.document AND d.current_version=k.version
 WHERE d.acl='tenant' AND d.service='checkout'
 AND ((d.kind='log' AND x->>'kind'='observation') OR
      (d.kind='runbook' AND x->>'kind'='hypothesis' AND lower(k.body) LIKE 'possible cause:%'));
 IF observations IS NULL OR refs IS DISTINCT FROM f->'citations'
    OR jsonb_array_length(refs) IS DISTINCT FROM jsonb_array_length(f->'claims')
    OR hypotheses IS DISTINCT FROM f->'probable_causes'
    OR f->'insufficient' IS DISTINCT FROM 'false'::jsonb
    OR coalesce(f->'review_required','false') IS DISTINCT FROM 'false'::jsonb
    OR (f->>'summary' IS DISTINCT FROM observations AND
        (f->>'model' IS DISTINCT FROM 'fixture-extract-v1' OR
         f->>'summary' IS DISTINCT FROM 'checkout incident under review'))
 THEN RETURN false; END IF;
 expected:='Investigation: '||(f->>'summary')||E'\n'||
    coalesce((SELECT string_agg(value,E'\n' ORDER BY n)||E'\n'
       FROM jsonb_array_elements_text(hypotheses) WITH ORDINALITY AS h(value,n)),'')||
    'Evidence: '||(SELECT string_agg(value,', ' ORDER BY n)
       FROM jsonb_array_elements_text(refs) WITH ORDINALITY AS r(value,n));
 IF v=1 THEN RETURN body=expected; END IF;
 RETURN body IN (expected||E'\nReviewer: Review requested',expected||E'\nReviewer: Escalate for review');
END $$;

CREATE FUNCTION a1.validate_comment() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog,a1 AS $$
BEGIN
 IF NOT eligible_0006(NEW.tenant,NEW.incident) OR
    matches_finding(NEW.tenant,NEW.incident,NEW.version,NEW.action->>'body') IS NOT TRUE
 THEN RAISE EXCEPTION 'comment does not match finding' USING ERRCODE='23514'; END IF;
 RETURN NEW;
END $$;

-- Also protect pending proposals created before this migration.
CREATE FUNCTION a1.eligible(t uuid,i uuid) RETURNS boolean LANGUAGE plpgsql SET search_path=pg_catalog,a1 AS $$
DECLARE p proposals;
BEGIN
 IF NOT eligible_0006(t,i) THEN RETURN false; END IF;
 SELECT x.* INTO p FROM proposals x JOIN flows USING(tenant,incident,version)
 WHERE x.tenant=t AND x.incident=i;
 IF NOT FOUND THEN RETURN true; END IF;
 RETURN matches_finding(t,i,p.version,p.action->>'body') IS TRUE;
END $$;

-- A negative decision grants no capability. Resolve the immutable digest
-- internally, without returning the action or requiring access to its quotes.
CREATE FUNCTION a1.review(i uuid,v int,hash text,payload jsonb,choice text,note text) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,a1,bridge AS $$
DECLARE u record; f flows; p proposals; d decisions;
BEGIN
 IF choice IS DISTINCT FROM 'reject' THEN
  IF hash IS NULL OR payload IS NULL THEN RETURN 'stale'; END IF;
  RETURN review_0006(i,v,hash,payload,choice,note);
 END IF;
 SELECT * INTO u FROM bridge.identity();
 IF u.role IS DISTINCT FROM 'lead' OR EXISTS(SELECT FROM sources WHERE tenant=u.tenant AND principal=u.principal)
 THEN RETURN 'denied'; END IF;
 SELECT * INTO f FROM flows WHERE tenant=u.tenant AND incident=i FOR UPDATE;
 IF NOT FOUND THEN RETURN 'missing'; END IF;
 SELECT * INTO p FROM proposals WHERE tenant=f.tenant AND incident=i AND version=f.version;
 IF NOT FOUND OR v IS DISTINCT FROM f.version THEN RETURN 'stale'; END IF;
 IF u.principal=p.author THEN RETURN 'denied'; END IF;
 PERFORM 1 FROM memberships WHERE tenant=f.tenant AND principal=u.principal AND role='lead' FOR SHARE;
 IF NOT FOUND THEN RETURN 'denied'; END IF;
 IF (hash IS NOT NULL OR payload IS NOT NULL) AND
    ((hash,payload) IS DISTINCT FROM (p.digest,p.action)
     OR fingerprint(payload) IS DISTINCT FROM hash) THEN RETURN 'stale'; END IF;
 SELECT * INTO d FROM decisions WHERE tenant=f.tenant AND incident=i AND version=v;
 IF FOUND THEN
  IF (d.actor,d.verdict,d.reason)=(u.principal,choice,note) THEN RETURN 'replay'; END IF;
  RETURN 'conflict';
 END IF;
 IF f.state<>'waiting' THEN RETURN 'conflict'; END IF;
 IF p.expires<=clock_timestamp() THEN RETURN 'expired'; END IF;
 INSERT INTO decisions(tenant,incident,version,digest,actor,verdict,reason)
 VALUES(f.tenant,i,v,p.digest,u.principal,'reject',note);
 UPDATE flows SET state='rejecting' WHERE tenant=f.tenant AND incident=i;
 RETURN 'recorded';
END $$;

CREATE FUNCTION a1.take() RETURNS TABLE(t uuid,i uuid,v int,step text,op uuid,snap jsonb)
 LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,a1 AS $$
 SELECT f.tenant,f.incident,f.version,f.state,o.operation,c.snapshot FROM flows f
 JOIN proposals p USING(tenant,incident,version)
 LEFT JOIN outbox o USING(tenant,incident,version)
 LEFT JOIN checkpoints c ON c.tenant=f.tenant AND c.incident=f.incident AND c.phase='waiting'
 WHERE f.state IN ('approved','rejecting','uncertain')
 OR (f.state='waiting' AND p.expires<=clock_timestamp())
 ORDER BY f.failures,(f.state='uncertain') DESC,p.expires,f.incident
 LIMIT 1 FOR UPDATE OF f SKIP LOCKED
$$;

CREATE FUNCTION a1.clear_failures() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 IF NEW.state<>OLD.state AND NEW.state<>'manual_review' THEN
  NEW.failures:=0;
  NEW.fault:=NULL;
 END IF;
 RETURN NEW;
END $$;

CREATE FUNCTION a1.fail_dispatch(t uuid,i uuid,v int,prior text,code text) RETURNS text
 LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,a1 AS $$
DECLARE current_step text;
BEGIN
 UPDATE flows SET failures=failures+1,fault=code,
   state=CASE WHEN failures=1 OR code='invalid_checkpoint' THEN 'manual_review' ELSE state END
 WHERE tenant=t AND incident=i AND version=v AND state=prior
 AND (state IN ('approved','rejecting','uncertain') OR
      (state='waiting' AND EXISTS(SELECT FROM proposals p WHERE p.tenant=t AND p.incident=i
        AND p.version=v AND p.expires<=clock_timestamp())))
 AND code IN ('invalid_checkpoint','dispatch_failure')
 RETURNING state INTO STRICT current_step;
 IF current_step='manual_review' THEN
  UPDATE outbox SET state='blocked' WHERE tenant=t AND incident=i AND version=v AND state='pending';
  RETURN 'manual_review';
 END IF;
 RETURN 'retry';
END $$;

REVOKE ALL ON FUNCTION a1.take(),a1.review(uuid,int,text,jsonb,text,text),
 a1.fail_dispatch(uuid,uuid,int,text,text),a1.matches_finding(uuid,uuid,int,text),
 a1.validate_comment(),a1.clear_failures(),a1.eligible(uuid,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION a1.take(),a1.fail_dispatch(uuid,uuid,int,text,text) TO db_dispatch;
GRANT EXECUTE ON FUNCTION a1.review(uuid,int,text,jsonb,text,text) TO db_api;
RESET ROLE;
RESET search_path;
CREATE TRIGGER validate_comment BEFORE INSERT ON a1.proposals FOR EACH ROW EXECUTE FUNCTION a1.validate_comment();
CREATE TRIGGER clear_failures BEFORE UPDATE OF state ON a1.flows FOR EACH ROW EXECUTE FUNCTION a1.clear_failures();
