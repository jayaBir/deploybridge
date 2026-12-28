"""Pin dedicated installations and retire obsolete assignment proposals."""

from pathlib import Path

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    sql = Path(__file__).with_name("regional.sql").read_text(encoding="utf8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    op.execute("""
    DO $$ BEGIN
      IF EXISTS(SELECT FROM b1.deployment) OR EXISTS(SELECT FROM b1.cases WHERE state='stale') THEN
        RAISE EXCEPTION 'restore authorized backup to preserve regional identity and stale decisions';
      END IF;
    END $$;
    DROP TRIGGER retire ON b1.installations;
    DROP FUNCTION b1.retire(),b1.regional();
    DROP TABLE b1.deployment;
    ALTER TABLE b1.cases DROP CONSTRAINT cases_state_check,
      ADD CHECK(state IN ('hold','pending','ready','rejected','manual','uncertain','recorded'));
    """)
