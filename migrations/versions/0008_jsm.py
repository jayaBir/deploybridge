"""Opt-in JSM routing and durable single-send fence."""

from pathlib import Path

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    sql = Path(__file__).with_name("jsm.sql").read_text(encoding="utf8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    op.execute("""
    DO $$ BEGIN
      IF EXISTS(SELECT FROM a1.proposals WHERE action ? 'jsm') THEN
        RAISE EXCEPTION 'restore authorized backup and reconcile remote operations';
      END IF;
    END $$;
    DROP TRIGGER route ON a1.proposals;
    DROP TRIGGER marker ON a1.outbox;
    DROP FUNCTION a1.route(),a1.marker(),a1.take(),a1.advance(uuid,uuid,int,uuid,text,jsonb),
      a1.claim_remote(uuid,uuid),a1.finish_remote(uuid,uuid,int,text,int,text),a1.begin_post(uuid,uuid,int);
    DROP FUNCTION a1.allowed(uuid,uuid,int);
    ALTER FUNCTION a1.take_0007() RENAME TO take;
    ALTER FUNCTION a1.advance_0007(uuid,uuid,int,uuid,text,jsonb) RENAME TO advance;
    GRANT EXECUTE ON FUNCTION a1.take(),a1.advance(uuid,uuid,int,uuid,text,jsonb) TO db_dispatch;
    DROP TABLE a1.remote;
    ALTER TABLE bridge.targets DROP COLUMN cloud,DROP COLUMN issue,DROP COLUMN ticket,DROP COLUMN account;
    """)
