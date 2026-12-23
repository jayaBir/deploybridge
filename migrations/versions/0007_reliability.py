"""Quarantine, rejection without disclosure, and database-verified comments."""

from pathlib import Path

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    sql = Path(__file__).with_name("reliability.sql").read_text(encoding="utf8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    # Keep quarantined flows closed. Never convert uncertainty to a pending send.
    op.execute("""
    DROP TRIGGER validate_comment ON a1.proposals;
    DROP TRIGGER clear_failures ON a1.flows;
    DROP FUNCTION a1.validate_comment(),a1.clear_failures(),a1.fail_dispatch(uuid,uuid,int,text,text);
    DROP FUNCTION a1.take(),a1.review(uuid,int,text,jsonb,text,text),a1.eligible(uuid,uuid);
    DROP FUNCTION a1.matches_finding(uuid,uuid,int,text);
    ALTER FUNCTION a1.take_0006() RENAME TO take;
    ALTER FUNCTION a1.review_0006(uuid,int,text,jsonb,text,text) RENAME TO review;
    ALTER FUNCTION a1.eligible_0006(uuid,uuid) RENAME TO eligible;
    GRANT EXECUTE ON FUNCTION a1.take() TO db_dispatch;
    GRANT EXECUTE ON FUNCTION a1.review(uuid,int,text,jsonb,text,text) TO db_api;
    ALTER TABLE a1.flows DROP COLUMN failures,DROP COLUMN fault;
    """)
