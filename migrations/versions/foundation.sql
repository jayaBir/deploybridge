CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA bridge;
REVOKE ALL ON SCHEMA bridge FROM PUBLIC;
GRANT USAGE ON SCHEMA bridge TO db_api, db_worker;
SET LOCAL search_path TO bridge,pg_catalog;
CREATE TABLE tenants(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL UNIQUE);
CREATE TABLE principals(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL UNIQUE);
CREATE TABLE memberships(tenant uuid REFERENCES tenants, principal uuid REFERENCES principals,
 role text NOT NULL CHECK(role IN ('reader','source')), token_hash text NOT NULL UNIQUE,
 PRIMARY KEY(tenant,principal));
CREATE TABLE sources(tenant uuid NOT NULL, name text NOT NULL, principal uuid NOT NULL,
 PRIMARY KEY(tenant,name), UNIQUE(tenant,principal), FOREIGN KEY(tenant,principal) REFERENCES memberships);
CREATE FUNCTION identity() RETURNS TABLE(tenant uuid,principal uuid,role text,source text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,bridge AS $$
 SELECT m.tenant,m.principal,m.role,s.name FROM memberships m LEFT JOIN sources s USING(tenant,principal)
 WHERE m.token_hash=encode(sha256(convert_to(current_setting('bridge.token',true),'UTF8')),'hex') $$;
REVOKE ALL ON FUNCTION identity() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity() TO db_api;
CREATE TABLE incidents(tenant uuid REFERENCES tenants, id uuid NOT NULL DEFAULT gen_random_uuid(),
 source text NOT NULL,event_id text NOT NULL, fingerprint text NOT NULL, payload jsonb NOT NULL,
 created timestamptz NOT NULL DEFAULT now(),PRIMARY KEY(tenant,id), UNIQUE(tenant,source,event_id),
 FOREIGN KEY(tenant,source) REFERENCES sources);
CREATE TABLE deliveries(tenant uuid NOT NULL,source text NOT NULL,key text NOT NULL, incident uuid NOT NULL,
 PRIMARY KEY(tenant,source,key), FOREIGN KEY(tenant,incident) REFERENCES incidents);
CREATE TABLE jobs(tenant uuid NOT NULL,id uuid NOT NULL DEFAULT gen_random_uuid(),incident uuid NOT NULL,
 correlation uuid NOT NULL,state text NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','running','retry','succeeded','failed')),
 attempt integer NOT NULL DEFAULT 0 CHECK(attempt BETWEEN 0 AND 5), epoch bigint NOT NULL DEFAULT 0,
 owner uuid, expires timestamptz, due timestamptz NOT NULL DEFAULT now(), result text,
 PRIMARY KEY(tenant,id), UNIQUE(tenant,incident), FOREIGN KEY(tenant,incident) REFERENCES incidents,
 CHECK ((state='running')=(owner IS NOT NULL AND expires IS NOT NULL)));
CREATE INDEX jobs_schedule ON jobs(due) WHERE state IN ('pending','retry','running');
CREATE TABLE audit(tenant uuid NOT NULL, id bigint GENERATED ALWAYS AS IDENTITY,incident uuid NOT NULL,
 job uuid NOT NULL,correlation uuid NOT NULL, event text NOT NULL,created timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(tenant,id),FOREIGN KEY(tenant,incident) REFERENCES incidents,FOREIGN KEY(tenant,job) REFERENCES jobs);
DO $$ DECLARE t text; BEGIN FOREACH t IN ARRAY ARRAY['incidents','deliveries','jobs','audit'] LOOP
 EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY',t);
 EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY',t);
 EXECUTE format('CREATE POLICY tenant_read ON %I FOR SELECT TO db_api USING(tenant=(SELECT tenant FROM bridge.identity()))',t);
 EXECUTE format('CREATE POLICY source_insert ON %I FOR INSERT TO db_api WITH CHECK(tenant=(SELECT tenant FROM bridge.identity() WHERE role=''source''))',t);
 END LOOP; END $$;
CREATE POLICY source_identity ON incidents AS RESTRICTIVE FOR INSERT TO db_api
 WITH CHECK(source=(SELECT source FROM bridge.identity()));
CREATE POLICY delivery_identity ON deliveries AS RESTRICTIVE FOR INSERT TO db_api
 WITH CHECK(source=(SELECT source FROM bridge.identity()));
GRANT SELECT,INSERT ON incidents,deliveries,jobs,audit TO db_api;

CREATE FUNCTION log_transition() RETURNS trigger LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
 RAISE NOTICE USING MESSAGE = 'bridge:' || json_build_object(
 'event',NEW.event,'tenant',NEW.tenant,'incident',NEW.incident,
 'job',NEW.job,'request_id',NEW.correlation)::text;
 RETURN NEW;
END $$;
CREATE TRIGGER audit_notice AFTER INSERT ON audit FOR EACH ROW EXECUTE FUNCTION log_transition();
