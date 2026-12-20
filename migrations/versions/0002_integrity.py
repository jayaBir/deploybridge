"""Constrain intake writes and enforce source and job provenance."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        REVOKE INSERT ON bridge.jobs, bridge.audit FROM db_api;
        GRANT INSERT (tenant, incident, correlation) ON bridge.jobs TO db_api;
        GRANT INSERT (tenant, incident, job, correlation, event) ON bridge.audit TO db_api;

        ALTER TABLE bridge.jobs ADD CONSTRAINT lease_shape CHECK (
            (state = 'running') = (owner IS NOT NULL) AND
            (state = 'running') = (expires IS NOT NULL)
        ), ADD CONSTRAINT job_incident_key UNIQUE (tenant, incident, id);
        ALTER TABLE bridge.audit ADD CONSTRAINT audit_job_incident
            FOREIGN KEY (tenant, incident, job) REFERENCES bridge.jobs (tenant, incident, id);
        ALTER TABLE bridge.incidents ADD CONSTRAINT incident_source_key UNIQUE (tenant, source, id);
        ALTER TABLE bridge.deliveries ADD CONSTRAINT delivery_source_incident
            FOREIGN KEY (tenant, source, incident) REFERENCES bridge.incidents (tenant, source, id);

        CREATE POLICY initial_job ON bridge.jobs AS RESTRICTIVE FOR INSERT TO db_api
            WITH CHECK (EXISTS (
                SELECT 1 FROM bridge.incidents i WHERE i.tenant = jobs.tenant
                AND i.id = jobs.incident AND i.source = (SELECT source FROM bridge.identity())
            ));
        CREATE POLICY intake_events ON bridge.audit AS RESTRICTIVE FOR INSERT TO db_api
            WITH CHECK (event IN ('incident_acceptance','incident_duplicate','job_creation')
                AND EXISTS (SELECT 1 FROM bridge.incidents i WHERE i.tenant = audit.tenant
                AND i.id = audit.incident AND i.source = (SELECT source FROM bridge.identity())));
        ALTER POLICY scheduler_audit ON bridge.audit WITH CHECK (
            event IN ('job_claim','job_retry','job_completion','job_failed')
        );
    """)


def downgrade():
    op.execute("""
        ALTER POLICY scheduler_audit ON bridge.audit WITH CHECK (true);
        DROP POLICY intake_events ON bridge.audit;
        DROP POLICY initial_job ON bridge.jobs;
        ALTER TABLE bridge.deliveries DROP CONSTRAINT delivery_source_incident;
        ALTER TABLE bridge.incidents DROP CONSTRAINT incident_source_key;
        ALTER TABLE bridge.audit DROP CONSTRAINT audit_job_incident;
        ALTER TABLE bridge.jobs DROP CONSTRAINT job_incident_key, DROP CONSTRAINT lease_shape;
        REVOKE INSERT (tenant, incident, correlation) ON bridge.jobs FROM db_api;
        REVOKE INSERT (tenant, incident, job, correlation, event) ON bridge.audit FROM db_api;
        GRANT INSERT ON bridge.jobs, bridge.audit TO db_api;
    """)
