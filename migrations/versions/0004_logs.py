"""Bind log revisions to event time and optionally to one incident."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    ALTER TABLE bridge.revisions ADD COLUMN observed_at timestamptz,
      ADD COLUMN linked_incident uuid,
      ADD CONSTRAINT log_incident FOREIGN KEY(tenant,linked_incident)
        REFERENCES bridge.incidents(tenant,id);
    CREATE INDEX log_window ON bridge.revisions(tenant,linked_incident,observed_at)
      WHERE observed_at IS NOT NULL;
    CREATE FUNCTION bridge.check_log() RETURNS trigger LANGUAGE plpgsql
      SET search_path=pg_catalog,bridge AS $$
    BEGIN
      IF NOT EXISTS (SELECT FROM documents d WHERE d.tenant=NEW.tenant AND d.id=NEW.document
        AND ((d.kind='runbook' AND NEW.observed_at IS NULL AND NEW.linked_incident IS NULL)
          OR (d.kind='log' AND NEW.observed_at IS NOT NULL AND isfinite(NEW.observed_at)
          AND (NEW.linked_incident IS NULL OR EXISTS(SELECT FROM incidents i
          WHERE i.tenant=NEW.tenant AND i.id=NEW.linked_incident AND i.payload->>'service'=d.service)))))
      THEN RAISE EXCEPTION 'invalid evidence metadata' USING ERRCODE='23514'; END IF;
      RETURN NEW;
    END $$;
    CREATE TRIGGER validate_log BEFORE INSERT ON bridge.revisions
      FOR EACH ROW EXECUTE FUNCTION bridge.check_log();
    CREATE POLICY scoped_logs ON bridge.revisions AS RESTRICTIVE FOR SELECT TO db_worker
      USING (EXISTS (SELECT FROM bridge.documents d CROSS JOIN bridge.context() i
        WHERE d.tenant=revisions.tenant AND d.id=revisions.document AND i.tenant=d.tenant
        AND (d.kind='runbook' OR (observed_at IS NOT NULL
        AND (linked_incident=i.id OR (linked_incident IS NULL AND observed_at BETWEEN
        (i.payload->>'occurred_at')::timestamptz - interval '24 hours' AND
        (i.payload->>'occurred_at')::timestamptz + interval '24 hours'))))));
    CREATE POLICY scoped_chunks ON bridge.chunks AS RESTRICTIVE FOR SELECT TO db_worker
      USING (EXISTS(SELECT FROM bridge.revisions r WHERE r.tenant=chunks.tenant
        AND r.document=chunks.document AND r.version=chunks.version));
    """)


def downgrade():
    op.execute("""
    DROP POLICY scoped_chunks ON bridge.chunks;
    DROP POLICY scoped_logs ON bridge.revisions;
    DROP TRIGGER validate_log ON bridge.revisions;
    DROP FUNCTION bridge.check_log();
    ALTER TABLE bridge.revisions DROP COLUMN linked_incident,DROP COLUMN observed_at;
    """)
