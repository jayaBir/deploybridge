"""Closed-network AWS entry points. No provider dispatcher or development seeding."""

import os
import re
import sys
import time

from sqlalchemy import text
from sqlalchemy.engine import URL

from deploybridge.alder import SimulatedServiceNow, require_region
from deploybridge.config import engine


def configure(command: str) -> str:
    profile = os.environ["PROFILE"]
    dedicated = profile == "alder"
    region = "eu-west-1" if dedicated else "us-east-1"
    jobs = {
        "api": ("API_URL", "db_api"),
        "migrate": ("MIGRATION_URL", "bridge_migrator"),
    }
    if dedicated:
        jobs["retention"] = ("DISPATCH_URL", "db_dispatch")
    else:
        jobs["worker"] = ("WORKER_URL", "db_worker")
    host = os.environ["DB_HOST"]
    password = os.environ.pop("DB_PASSWORD")
    if (
        profile not in {"alder", "meadowline"}
        or command not in jobs
        or not password
        or os.environ.get("AWS_REGION") != region
        or not re.fullmatch(
            r"db6-"
            + profile
            + r"\.[a-z0-9-]+\."
            + re.escape(region)
            + r"\.rds\.amazonaws\.com",
            host,
        )
    ):
        raise RuntimeError("Invalid regional runtime")
    setting, role = jobs[command]
    os.environ.update(
        APP_ENV="production",
        ALDER_ONLY="1" if dedicated else "0",
        INVESTIGATION_MODE="simulation",
    )
    os.environ[setting] = URL.create(
        "postgresql+psycopg",
        username=role,
        password=password,
        host=host,
        port=5432,
        database="bridge",
        query={"sslmode": "verify-full", "sslrootcert": "/app/rds.pem"},
    ).render_as_string(hide_password=False)
    return setting


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    with engine("MIGRATION_URL").connect() as lock:
        if not lock.scalar(text("select pg_try_advisory_lock(6010)")):
            raise RuntimeError("Migration already active")
        try:
            if lock.scalar(text("select to_regclass('bridge.tenants') is not null")):
                if not lock.scalar(
                    text("select to_regclass('b1.deployment') is not null")
                ):
                    raise RuntimeError("Review existing installation before upgrade")
                if os.environ["ALDER_ONLY"] == "1":
                    require_region(lock)
                elif lock.scalar(text("select exists(select from b1.deployment)")):
                    raise RuntimeError("Unexpected dedicated installation")
            elif lock.scalar(
                text("""select exists(
                select from pg_namespace where nspname not in ('public','information_schema') and nspname !~ '^pg_'
                union all select from pg_class where relnamespace='public'::regnamespace
                 and relkind in ('r','v','m','p','f'))""")
            ):
                raise RuntimeError("Unexpected existing database")
            lock.commit()
            command.upgrade(Config("alembic.ini"), "head")
        finally:
            lock.rollback()
            lock.execute(text("select pg_advisory_unlock(6010)"))


def main() -> None:
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    setting = configure(command)
    if command == "migrate":
        migrate()
        return
    with engine(setting).connect() as db:
        if not db.scalar(
            text("select exists(select from pg_extension where extname='vector')")
        ):
            raise RuntimeError("Missing vector extension")
    if command == "api":
        import uvicorn

        uvicorn.run(
            "deploybridge.api:app", host="127.0.0.1", port=8000, access_log=False
        )
    elif command == "worker":
        from deploybridge.worker import main as worker

        worker()
    else:
        with engine(setting).connect() as db:
            tenant = require_region(db)
        retention = SimulatedServiceNow(tenant, "eu-west-1", dedicated=True)
        while True:
            retention.purge()
            time.sleep(60)


if __name__ == "__main__":
    main()
