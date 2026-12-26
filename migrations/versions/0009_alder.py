"""Alder Quay offline regional workflow."""

from pathlib import Path

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    sql = Path(__file__).with_name("alder.sql").read_text(encoding="utf8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    op.execute("""
    DO $$ BEGIN
      IF EXISTS(SELECT FROM b1.profiles) THEN
        RAISE EXCEPTION 'restore approved regional backup before removing B1 history';
      END IF;
    END $$;
    DROP SCHEMA b1 CASCADE;
    """)
