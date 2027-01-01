from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    ALTER TABLE bridge.memberships DROP CONSTRAINT memberships_role_check,
      ADD CONSTRAINT memberships_role_check CHECK(role IN ('reader','source','manager'));
    CREATE TABLE bridge.documents(
      tenant uuid REFERENCES bridge.tenants,id uuid DEFAULT gen_random_uuid(),name text NOT NULL,
      service text NOT NULL,kind text NOT NULL CHECK(kind IN ('runbook','log')),
      acl text NOT NULL CHECK(acl IN ('tenant','manager')),current_version int,
      PRIMARY KEY(tenant,id), UNIQUE(tenant,service,kind,name));
    CREATE TABLE bridge.revisions(
      tenant uuid,document uuid,version int,ingestion uuid NOT NULL DEFAULT gen_random_uuid(),
      digest text NOT NULL,model text NOT NULL,created timestamptz DEFAULT now(),
      PRIMARY KEY(tenant,document,version),UNIQUE(tenant,ingestion),
      FOREIGN KEY(tenant,document) REFERENCES bridge.documents);
    ALTER TABLE bridge.documents ADD FOREIGN KEY(tenant,id,current_version)
      REFERENCES bridge.revisions(tenant,document,version);
    CREATE TABLE bridge.ingestions(
      tenant uuid REFERENCES bridge.tenants,id uuid DEFAULT gen_random_uuid(),
      revision_job uuid,created timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY(tenant,id),FOREIGN KEY(tenant,revision_job) REFERENCES bridge.revisions(tenant,ingestion),
      CHECK(revision_job IS NULL OR id=revision_job));
    ALTER TABLE bridge.ingestions ENABLE ROW LEVEL SECURITY;
    ALTER TABLE bridge.ingestions FORCE ROW LEVEL SECURITY;
    GRANT SELECT,INSERT ON bridge.ingestions TO db_api;
    CREATE POLICY manager_jobs ON bridge.ingestions TO db_api
      USING (tenant=(SELECT tenant FROM bridge.identity() WHERE role='manager'))
      WITH CHECK (tenant=(SELECT tenant FROM bridge.identity() WHERE role='manager'));
    CREATE TABLE bridge.chunks(
      tenant uuid,id uuid,document uuid NOT NULL,version int NOT NULL,
      start_pos int NOT NULL CHECK(start_pos>=0),body text NOT NULL CHECK(length(body)>0),
      embedding public.vector(384) NOT NULL,
      search tsvector GENERATED ALWAYS AS (to_tsvector('english',body)) STORED,
      PRIMARY KEY(tenant,id),UNIQUE(tenant,document,version,start_pos),
      FOREIGN KEY(tenant,document,version) REFERENCES bridge.revisions);
    CREATE INDEX chunks_search ON bridge.chunks USING gin(search);
    CREATE INDEX chunks_cosine ON bridge.chunks USING hnsw(embedding public.vector_cosine_ops);
    CREATE TABLE bridge.findings(tenant uuid, incident uuid, data jsonb NOT NULL,
      PRIMARY KEY(tenant,incident),FOREIGN KEY(tenant,incident) REFERENCES bridge.incidents);
    CREATE TABLE bridge.citations(tenant uuid,incident uuid,chunk uuid,
      PRIMARY KEY(tenant,incident,chunk), FOREIGN KEY(tenant,incident) REFERENCES bridge.findings,
      FOREIGN KEY(tenant,chunk) REFERENCES bridge.chunks);

    CREATE FUNCTION bridge.claim_scope() RETURNS TABLE(t uuid,i uuid)
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,bridge AS $$
      SELECT tenant,incident FROM jobs WHERE id=nullif(current_setting('bridge.job',true),'')::uuid
      AND owner=nullif(current_setting('bridge.owner',true),'')::uuid
      AND epoch=nullif(current_setting('bridge.epoch',true),'')::bigint
      AND state='running' AND expires>clock_timestamp() $$;
    GRANT CREATE ON SCHEMA bridge TO db_queue;
    ALTER FUNCTION bridge.claim_scope() OWNER TO db_queue;
    REVOKE ALL ON FUNCTION bridge.claim_scope() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION bridge.claim_scope() TO db_worker;
    GRANT SELECT ON bridge.incidents TO db_queue;
    CREATE POLICY scoped_incident ON bridge.incidents FOR SELECT TO db_queue
      USING ((tenant,id) IN (SELECT * FROM bridge.claim_scope()));
    CREATE FUNCTION bridge.context() RETURNS SETOF bridge.incidents
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,bridge AS $$
      SELECT * FROM incidents WHERE (tenant,id) IN (SELECT * FROM bridge.claim_scope()) $$;
    ALTER FUNCTION bridge.context() OWNER TO db_queue;
    REVOKE CREATE ON SCHEMA bridge FROM db_queue;
    REVOKE ALL ON FUNCTION bridge.context() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION bridge.context() TO db_worker;
    CREATE POLICY read_doc ON bridge.documents FOR SELECT TO db_api USING
      (tenant=(SELECT tenant FROM bridge.identity()) AND
       (acl='tenant' OR (SELECT role FROM bridge.identity())='manager'));
    CREATE POLICY claimed_doc ON bridge.documents FOR SELECT TO db_worker USING
      (acl='tenant' AND current_version IS NOT NULL AND EXISTS
       (SELECT FROM bridge.context() i WHERE i.tenant=documents.tenant AND i.payload->>'service'=documents.service));
    CREATE POLICY publish_doc ON bridge.documents FOR UPDATE TO db_api
      USING (tenant=(SELECT tenant FROM bridge.identity() WHERE role='manager'));
    GRANT UPDATE(current_version,acl) ON bridge.documents TO db_api;
    CREATE POLICY read_revision ON bridge.revisions FOR SELECT TO db_worker,db_api USING
      (EXISTS(SELECT FROM bridge.documents d WHERE d.tenant=revisions.tenant AND d.id=document
        AND (d.current_version=version OR current_user='db_api')));
    CREATE POLICY read_chunk ON bridge.chunks FOR SELECT TO db_worker,db_api USING
      (EXISTS(SELECT FROM bridge.documents d WHERE d.tenant=chunks.tenant AND d.id=document
        AND d.current_version=version));
    CREATE POLICY visible_citations ON bridge.citations FOR SELECT TO db_api USING
      (EXISTS(SELECT FROM bridge.chunks c WHERE c.tenant=citations.tenant AND c.id=chunk));
    CREATE POLICY visible_findings ON bridge.findings FOR SELECT TO db_api USING
      (tenant=(SELECT tenant FROM bridge.identity()) AND
       jsonb_array_length(data->'citations')=(SELECT count(*) FROM bridge.citations c
        WHERE c.tenant=findings.tenant AND c.incident=findings.incident));
    CREATE POLICY claimed_citations ON bridge.citations FOR INSERT TO db_worker WITH CHECK
      ((tenant,incident) IN (SELECT * FROM bridge.claim_scope()) AND
       EXISTS(SELECT FROM bridge.chunks c WHERE c.tenant=citations.tenant AND c.id=chunk));
    CREATE POLICY claimed_findings ON bridge.findings FOR INSERT TO db_worker WITH CHECK
      ((tenant,incident) IN (SELECT * FROM bridge.claim_scope()));
    GRANT INSERT ON bridge.findings,bridge.citations TO db_worker;
    """)
    for table in ("documents", "revisions", "chunks", "findings", "citations"):
        op.execute(f"""
        ALTER TABLE bridge.{table} ENABLE ROW LEVEL SECURITY;
        ALTER TABLE bridge.{table} FORCE ROW LEVEL SECURITY;
        GRANT SELECT ON bridge.{table} TO db_api;
        """)
        if table in ("documents", "revisions", "chunks"):
            op.execute(f"""
            GRANT SELECT ON bridge.{table} TO db_worker;
            GRANT INSERT ON bridge.{table} TO db_api;
            CREATE POLICY ingest ON bridge.{table} FOR INSERT TO db_api
              WITH CHECK (tenant=(SELECT tenant FROM bridge.identity() WHERE role='manager'));
            """)


def downgrade():
    op.execute("""
    DROP POLICY scoped_incident ON bridge.incidents;
    REVOKE SELECT ON bridge.incidents FROM db_queue;
    DROP TABLE bridge.ingestions,bridge.citations,bridge.findings,bridge.chunks,bridge.revisions,bridge.documents;
    DROP FUNCTION bridge.context(); DROP FUNCTION bridge.claim_scope();
    UPDATE bridge.memberships SET role='reader' WHERE role='manager';
    ALTER TABLE bridge.memberships DROP CONSTRAINT memberships_role_check,
      ADD CONSTRAINT memberships_role_check CHECK(role IN ('reader','source'));
    """)
