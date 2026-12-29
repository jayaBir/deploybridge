from contextlib import nullcontext

from alembic import context

from deploybridge.config import engine

provided = context.config.attributes.get("connection")
with (
    nullcontext(provided) if provided is not None else engine("MIGRATION_URL").begin()
) as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
