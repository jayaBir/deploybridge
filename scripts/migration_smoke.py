"""Test the cloud migration as a non-superuser on an isolated local database."""

import os
import subprocess
import sys

from sqlalchemy import text
from sqlalchemy.engine import make_url

from deploybridge.config import engine

if (
    os.environ["APP_ENV"] != "test"
    or make_url(os.environ["MIGRATION_URL"]).database != "bridge_test"
):
    raise SystemExit("Requires disposable CI database")
with (
    engine("MIGRATION_URL")
    .connect()
    .execution_options(isolation_level="AUTOCOMMIT") as db
):
    db.execute(text("create role bridge_migrator nologin nosuperuser nobypassrls"))
    db.execute(text("grant db_queue, db_flow to bridge_migrator"))
    db.execute(text("create database phase6_migration owner bridge_migrator"))

url = make_url(os.environ["MIGRATION_URL"]).set(database="phase6_migration")
os.environ["MIGRATION_URL"] = url.render_as_string(hide_password=False)
engine.cache_clear()
with engine("MIGRATION_URL").begin() as db:
    db.execute(text("create extension vector"))
os.environ["PGOPTIONS"] = "-c role=bridge_migrator"
os.environ["ALDER_ONLY"] = "0"
for _ in range(2):
    subprocess.run(
        [sys.executable, "-c", "from deploybridge.cloud import migrate; migrate()"],
        check=True,
    )
with engine("MIGRATION_URL").begin() as db:
    assert db.scalar(text("select version_num from alembic_version")) == "0010"
    assert not db.scalar(
        text("select has_schema_privilege('db_queue','bridge','CREATE')")
    )
    assert (
        db.scalar(text("select typname from pg_type where typname='vector'"))
        == "vector"
    )
print("Fresh non-superuser schema upgrade and restart passed")
