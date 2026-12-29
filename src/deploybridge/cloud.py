"""Closed-network AWS entry points. No provider dispatcher or development seeding."""

import os
import re
import sys
import time

from sqlalchemy import Connection, text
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


def check_login(db: Connection, expected: str) -> None:
    restricted = db.scalar(
        text("""select current_user = :expected and session_user = current_user
                and rolcanlogin and not (rolsuper or rolbypassrls or rolcreatedb
                or rolcreaterole or rolreplication)
                from pg_catalog.pg_roles where rolname = current_user"""),
        {"expected": expected},
    )
    if restricted is not True:
        raise RuntimeError("Restricted database login required")


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    with engine("MIGRATION_URL").begin() as lock:
        if not lock.scalar(text("select pg_try_advisory_xact_lock(6010)")):
            raise RuntimeError("Migration already active")
        dedicated = os.environ["ALDER_ONLY"] == "1"
        profile = "alder" if dedicated else "meadowline"
        fresh = not lock.scalar(
            text("select to_regclass('bridge.tenants') is not null")
        )
        if not fresh:
            if (
                not lock.scalar(
                    text("select to_regclass('bridge.cloud_profile') is not null")
                )
                or lock.scalar(text("select profile from bridge.cloud_profile"))
                != profile
            ):
                raise RuntimeError("Review existing installation before upgrade")
            if dedicated:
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
        cfg = Config("alembic.ini")
        cfg.attributes["connection"] = lock
        command.upgrade(cfg, "head")
        if fresh:
            lock.execute(
                text(
                    "create table bridge.cloud_profile (singleton boolean primary key default true check(singleton), profile text not null check(profile in ('alder','meadowline')))"
                )
            )
            lock.execute(
                text("insert into bridge.cloud_profile(profile) values(:profile)"),
                {"profile": profile},
            )
            lock.execute(
                text(
                    "grant select on bridge.cloud_profile to db_api,db_worker,db_dispatch"
                )
            )
            lock.execute(
                text(
                    "create policy pin_read on b1.deployment for select to bridge_migrator using(true)"
                )
            )
        if dedicated:
            lock.execute(
                text("revoke execute on all functions in schema a1 from db_dispatch")
            )
            lock.execute(
                text(
                    "revoke execute on function b1.work(text),b1.simulate(uuid,text,text,text) from db_dispatch"
                )
            )


def main() -> None:
    command = sys.argv[1] if len(sys.argv) == 2 else ""
    setting = configure(command)
    with engine(setting).connect() as db:
        check_login(
            db,
            {
                "api": "db_api",
                "worker": "db_worker",
                "retention": "db_dispatch",
                "migrate": "bridge_migrator",
            }[command],
        )
    if command == "migrate":
        migrate()
        return
    with engine(setting).connect() as db:
        if (
            db.scalar(text("select profile from bridge.cloud_profile"))
            != os.environ["PROFILE"]
        ):
            raise RuntimeError("Deployment profile mismatch")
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
