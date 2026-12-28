"""Provision runtime logins and synthetic identities in a local development database."""

import hashlib
import os
import sys

from psycopg import sql
from sqlalchemy import text
from sqlalchemy.engine import make_url

from deploybridge.config import engine


def verify_database(db, bootstrap):
    dedicated = os.getenv("ALDER_ONLY") == "1"
    pinned = db.scalar(
        text("select to_regclass('b1.deployment') is not null")
    ) and db.scalar(text("select exists(select from b1.deployment)"))
    if pinned:
        if not dedicated or db.scalar(text("select b1.regional()")) is None:
            raise SystemExit("Regional database identity mismatch")
        # Reopening a verified installation must not restore withdrawn access.
        return True
    if not dedicated:
        return False
    if bootstrap:
        occupied = db.scalar(
            text("""select exists(
            select from pg_namespace where nspname not in ('public','information_schema') and nspname !~ '^pg_'
            union all select from pg_class where relnamespace='public'::regnamespace
            union all select from pg_proc where pronamespace='public'::regnamespace)""")
        )
    else:
        db.execute(text("lock table bridge.tenants in share row exclusive mode"))
        occupied = db.scalar(text("select exists(select from bridge.tenants)"))
    if occupied:
        raise SystemExit("Refusing to adopt an existing database for Alder Quay")
    return False


def main():
    if os.environ["APP_ENV"] not in ("development", "test"):
        raise SystemExit("Local bootstrap requires development or test mode")
    with engine("MIGRATION_URL").begin() as db:
        if verify_database(db, sys.argv[1] == "roles"):
            return
        if sys.argv[1] == "roles":
            if not db.scalar(text("select 1 from pg_roles where rolname='db_queue'")):
                db.execute(text("create role db_queue nologin nosuperuser nobypassrls"))
            if not db.scalar(text("select 1 from pg_roles where rolname='db_flow'")):
                db.execute(text("create role db_flow nologin nosuperuser nobypassrls"))
            for name, setting in [
                ("db_api", "API_URL"),
                ("db_worker", "WORKER_URL"),
                ("db_dispatch", "DISPATCH_URL"),
            ]:
                if not db.scalar(
                    text("select 1 from pg_roles where rolname=:n"), dict(n=name)
                ):
                    raw = db.connection.driver_connection
                    raw.execute(
                        sql.SQL(
                            "CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}"
                        ).format(
                            sql.Identifier(name),
                            sql.Literal(make_url(os.environ[setting]).password),
                        )
                    )
            return
        for code, name in [("A", "Meadowline Retail"), ("B", "Alder Quay Logistics")]:
            if os.getenv("ALDER_ONLY") == "1" and code != "B":
                continue
            tenant = db.scalar(
                text(
                    "insert into bridge.tenants(name) values(:n) on conflict(name) do update set name=excluded.name returning id"
                ),
                dict(n=name),
            )
            roles = ["reader", "source"]
            if os.getenv(f"TOKEN_{code}_MANAGER"):
                roles.append("manager")
            if code == "A":
                roles.append("lead")
                db.execute(
                    text(
                        "insert into bridge.targets values(:t,'checkout','MEADOW-1') on conflict do nothing"
                    ),
                    dict(t=tenant),
                )
            if code == "B":
                db.execute(
                    text(
                        "insert into b1.installations(tenant,region) values(:t,'eu-west-1') on conflict do nothing"
                    ),
                    dict(t=tenant),
                )
            for role in roles:
                principal = db.scalar(
                    text(
                        "insert into bridge.principals(name) values(:n) on conflict(name) do update set name=excluded.name returning id"
                    ),
                    dict(n=f"{code}/{role}"),
                )
                token = os.environ[f"TOKEN_{code}_{role.upper()}"]
                if len(token) < 32:
                    raise SystemExit("Development token too short")
                db.execute(
                    text("""insert into bridge.memberships values(:t,:p,:r,:h) on conflict(tenant,principal)
                    do update set token_hash=excluded.token_hash,role=excluded.role"""),
                    dict(
                        t=tenant,
                        p=principal,
                        r=role,
                        h=hashlib.sha256(token.encode()).hexdigest(),
                    ),
                )
                if code == "B":
                    seat = {
                        "source": "analyst",
                        "reader": "supervisor",
                        "manager": "security",
                    }[role]
                    db.execute(
                        text("""insert into b1.roster(tenant,principal,person,membership,seat,enroll)
                    values(:t,:p,gen_random_uuid(),:r,:s,:admin) on conflict do nothing"""),
                        dict(
                            t=tenant,
                            p=principal,
                            r=role,
                            s=seat,
                            admin=role == "manager",
                        ),
                    )
                if role == "source":
                    db.execute(
                        text(
                            "insert into bridge.sources values(:t,'relay',:p) on conflict do nothing"
                        ),
                        dict(t=tenant, p=principal),
                    )
        if os.getenv("ALDER_ONLY") == "1":
            db.execute(
                text("insert into b1.deployment(tenant) values(:tenant)"),
                dict(tenant=tenant),
            )
            if db.scalar(text("select b1.regional()")) != tenant:
                raise SystemExit("Regional installation rejected")


if __name__ == "__main__":
    main()
