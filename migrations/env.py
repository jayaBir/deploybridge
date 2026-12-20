from alembic import context

from deploybridge.config import engine

with engine("MIGRATION_URL").begin() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
