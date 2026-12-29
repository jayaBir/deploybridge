"""Test the cloud migrations on empty, disposable PostgreSQL databases."""

import os
import subprocess
import sys

from sqlalchemy import text
from sqlalchemy.engine import make_url

from deploybridge.config import engine


def run_upgrade(url, dedicated, success=True):
    env = dict(
        os.environ,
        MIGRATION_URL=url.render_as_string(hide_password=False),
        PGOPTIONS="-c role=bridge_migrator",
        ALDER_ONLY="1" if dedicated else "0",
    )
    result = subprocess.run(
        [sys.executable, "-c", "from deploybridge.cloud import migrate; migrate()"],
        env=env,
        capture_output=not success,
        check=success,
    )
    if not success:
        assert (
            result.returncode != 0 and b"Review existing installation" in result.stderr
        )


if (
    os.environ["APP_ENV"] != "test"
    or make_url(os.environ["MIGRATION_URL"]).database != "bridge_test"
):
    raise SystemExit("Requires disposable CI database")
admin = engine("MIGRATION_URL")
with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
    db.execute(text("create role bridge_migrator nologin nosuperuser nobypassrls"))
    db.execute(text("grant db_queue, db_flow to bridge_migrator"))
    for name in ("phase6_shared", "phase6_dedicated"):
        db.execute(text(f"create database {name} owner bridge_migrator"))

for dedicated in (False, True):
    url = admin.url.set(database="phase6_dedicated" if dedicated else "phase6_shared")
    os.environ["MIGRATION_URL"] = url.render_as_string(hide_password=False)
    engine.cache_clear()
    with engine("MIGRATION_URL").begin() as db:
        db.execute(text("create extension vector"))
    run_upgrade(url, dedicated)
    run_upgrade(url, not dedicated, False)
    with engine("MIGRATION_URL").begin() as db:
        assert db.scalar(text("select version_num from alembic_version")) == "0010"
        assert (
            db.scalar(
                text(
                    "select pg_get_userbyid(relowner) from pg_class where oid='bridge.cloud_profile'::regclass"
                )
            )
            == "bridge_migrator"
        )
        assert not db.scalar(
            text("select has_schema_privilege('db_queue','bridge','CREATE')")
        )
        assert (
            db.scalar(text("select typname from pg_type where typname='vector'"))
            == "vector"
        )
        if dedicated:
            assert not db.scalar(
                text(
                    "select has_function_privilege('db_dispatch','b1.simulate(uuid,text,text,text)','EXECUTE')"
                )
            )
            assert db.scalar(
                text(
                    "select has_function_privilege('db_dispatch','b1.purge(uuid,text)','EXECUTE')"
                )
            )
            assert not db.scalar(
                text(
                    "select has_function_privilege('db_dispatch','a1.take()','EXECUTE')"
                )
            )
            db.execute(
                text("insert into bridge.tenants(name) values('Alder Quay Logistics')")
            )
            db.execute(
                text(
                    "insert into b1.installations(tenant,region) select id,'eu-west-1' from bridge.tenants"
                )
            )
            db.execute(
                text("insert into b1.deployment(tenant) select id from bridge.tenants")
            )
    run_upgrade(url, dedicated)
print("Both non-superuser migrations, profile denials and restarts passed")
