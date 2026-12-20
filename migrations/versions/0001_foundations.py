from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    sql = Path(__file__).with_name("foundation.sql").read_text(encoding="utf8")
    op.get_bind().connection.driver_connection.execute(sql)
    queue = Path(__file__).with_name("queue.sql").read_text(encoding="utf8")
    op.get_bind().connection.driver_connection.execute(queue)


def downgrade():
    op.execute("DROP SCHEMA bridge CASCADE")
