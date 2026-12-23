"""Use one trusted log window and enforce exact citation sets."""

from alembic import op

revision = "0005"
down_revision = "0004"


def window(duration):
    op.execute(f"""
    ALTER POLICY scoped_logs ON bridge.revisions USING
    (EXISTS (SELECT FROM bridge.documents d CROSS JOIN bridge.context() i
      WHERE d.tenant=revisions.tenant AND d.id=revisions.document AND i.tenant=d.tenant
      AND (d.kind='runbook' OR (observed_at IS NOT NULL
      AND (linked_incident=i.id OR (linked_incident IS NULL AND observed_at BETWEEN
      (i.payload->>'occurred_at')::timestamptz - {duration} AND
      (i.payload->>'occurred_at')::timestamptz + {duration}))))));
    """)


def upgrade():
    op.execute("""
    CREATE FUNCTION bridge.log_window() RETURNS interval LANGUAGE sql IMMUTABLE
      AS $$ SELECT interval '30 minutes' $$;
    REVOKE ALL ON FUNCTION bridge.log_window() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION bridge.log_window() TO db_worker;
    """)
    window("bridge.log_window()")
    op.execute("""
    ALTER POLICY visible_findings ON bridge.findings USING
      (tenant=(SELECT tenant FROM bridge.identity()) AND
       jsonb_typeof(data->'citations')='array' AND
       ARRAY(SELECT value FROM jsonb_array_elements_text(data->'citations') ORDER BY value)
       = ARRAY(SELECT c.chunk::text FROM bridge.citations c
         WHERE c.tenant=findings.tenant AND c.incident=findings.incident ORDER BY c.chunk::text));

    CREATE FUNCTION bridge.check_references() RETURNS trigger LANGUAGE plpgsql
      SECURITY DEFINER SET search_path=pg_catalog AS $$
    DECLARE payload jsonb; ids text[];
    BEGIN
      SELECT data INTO STRICT payload FROM bridge.findings
        WHERE tenant=NEW.tenant AND incident=NEW.incident;
      ids := ARRAY(SELECT c.chunk::text FROM bridge.citations c WHERE
        c.tenant=NEW.tenant AND c.incident=NEW.incident ORDER BY c.chunk::text);
      IF jsonb_typeof(payload->'citations') IS DISTINCT FROM 'array'
        OR ids <> ARRAY(SELECT value FROM jsonb_array_elements_text(payload->'citations') ORDER BY value)
        OR jsonb_typeof(payload->'claims') IS DISTINCT FROM 'array'
        OR jsonb_array_length(payload->'claims') <> cardinality(ids)
        OR ids <> ARRAY(SELECT DISTINCT x->>'citation'
          FROM jsonb_array_elements(payload->'claims') x ORDER BY 1)
          OR EXISTS(SELECT FROM jsonb_array_elements(payload->'claims') x
          WHERE NOT EXISTS(SELECT FROM bridge.chunks c WHERE c.tenant=NEW.tenant
          AND c.id::text=x->>'citation' AND c.body=x->>'quote'))
      THEN RAISE EXCEPTION 'citation set mismatch' USING ERRCODE='23514'; END IF;
      RETURN NULL;
    END $$;
    REVOKE ALL ON FUNCTION bridge.check_references() FROM PUBLIC;
    CREATE CONSTRAINT TRIGGER exact_finding AFTER INSERT OR UPDATE ON bridge.findings
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION bridge.check_references();
    CREATE CONSTRAINT TRIGGER exact_reference AFTER INSERT ON bridge.citations
      DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION bridge.check_references();
    """)


def downgrade():
    window("interval '24 hours'")
    op.execute("""
    DROP FUNCTION bridge.log_window();
    DROP TRIGGER exact_reference ON bridge.citations;
    DROP TRIGGER exact_finding ON bridge.findings;
    DROP FUNCTION bridge.check_references();
    ALTER POLICY visible_findings ON bridge.findings USING
      (tenant=(SELECT tenant FROM bridge.identity()) AND
       jsonb_array_length(data->'citations')=(SELECT count(*) FROM bridge.citations c
        WHERE c.tenant=findings.tenant AND c.incident=findings.incident));
    """)
