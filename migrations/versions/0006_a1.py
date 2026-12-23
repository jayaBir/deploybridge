"""A1 durable graph and recording boundary."""

from pathlib import Path

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    sql = Path(__file__).with_name("a1.sql").read_text(encoding="utf8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    op.execute("""
    DROP SCHEMA a1 CASCADE;
    DROP TABLE bridge.targets;
    DROP POLICY flow_findings ON bridge.findings;
    DROP POLICY flow_docs ON bridge.documents;
    DROP POLICY lock_docs ON bridge.documents;
    DROP POLICY flow_citations ON bridge.citations;
    DROP POLICY flow_chunks ON bridge.chunks;
    DROP POLICY flow_incidents ON bridge.incidents;
    REVOKE SELECT ON bridge.findings,bridge.documents,bridge.citations,bridge.chunks,bridge.incidents,bridge.sources FROM db_flow;
    REVOKE UPDATE(current_version) ON bridge.documents FROM db_flow;
    REVOKE SELECT(tenant,principal,role),UPDATE(role) ON bridge.memberships FROM db_flow;
    REVOKE EXECUTE ON FUNCTION bridge.identity(),bridge.claim_scope() FROM db_flow;
    REVOKE USAGE ON SCHEMA bridge FROM db_flow,db_dispatch;
    DELETE FROM bridge.memberships WHERE role='lead';
    ALTER TABLE bridge.memberships DROP CONSTRAINT memberships_role_check,
      ADD CHECK(role IN ('reader','source','manager'));
    """)
