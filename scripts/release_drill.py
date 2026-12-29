"""Offline Docker release exercise. No AWS, registry publication or host database."""

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

POSTGRES = "pgvector/pgvector:pg16@sha256:e6d8e5e37ceb25639628e11ca011b90ff6f2b7beb9c2698b2575f3b0038a4c30"
PRIOR = "ee7c4dd930fa6fca4d016e337c10bc27d91acfec"
HOSTS = {
    "meadowline": "db6-meadowline.local.us-east-1.rds.amazonaws.com",
    "alder": "db6-alder.local.eu-west-1.rds.amazonaws.com",
}


def docker(*args, env=None, data=None, check=True):
    result = subprocess.run(
        ["docker", *args],
        env={**os.environ, **(env or {})},
        input=data,
        text=True,
        capture_output=True,
    )
    if check and result.returncode:
        # Never echo command arguments, environment, SQL or raw service logs.
        raise RuntimeError(f"Docker {args[0]} failed ({result.returncode})")
    return result.stdout.strip() if check else result


def eventually(check):
    for _ in range(90):
        if check():
            return
        time.sleep(1)
    raise RuntimeError("Local readiness deadline exceeded")


def certificates(folder):
    tool = shutil.which("openssl") or r"C:\Program Files\Git\usr\bin\openssl.exe"
    cert = folder / "fixture.crt"
    key = folder / "fixture.key"
    subprocess.run(
        [
            tool,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=local-only",
            "-addext",
            "subjectAltName=" + ",".join("DNS:" + h for h in HOSTS.values()),
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        stderr=subprocess.DEVNULL,
    )
    cert.chmod(0o644)
    return key, cert


PROBE = """
import json,sys,urllib.request,time
token,mode=sys.stdin.read().split()
def fetch(path,body=None):
    req=urllib.request.Request("http://127.0.0.1:8000"+path,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization":"Bearer "+token,"Idempotency-Key":"local-release",
                 "Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=4) as response:
        return response.status,json.load(response)
assert fetch("/ready")[1]["ready"]
body=dict(source="relay",event_id="local-release",service="checkout",severity="high",
          occurred_at="2026-01-01T00:00:00Z",description="Synthetic checkout timeout")
status,receipt=fetch("/v1/incidents",body)
assert status==(202 if mode=="create" else 200)
for _ in range(60):
    if fetch(receipt["status_url"])[1]["state"]=="succeeded":
        break
    time.sleep(1)
else:
    raise RuntimeError("No completion")
print(json.dumps(receipt,sort_keys=True))
"""


def drill(candidate, previous, profile):
    dedicated = profile == "alder"
    with ExitStack() as cleanup:
        network = "bridge-drill-" + uuid4().hex
        folder = Path(cleanup.enter_context(tempfile.TemporaryDirectory()))
        key, cert = certificates(folder)
        docker("network", "create", "--internal", network)
        cleanup.callback(docker, "network", "rm", network)

        def start(*args, env):
            cid = docker(
                "run", "--pull=never", "--network", network, "-d", *args, env=env
            )
            cleanup.callback(docker, "rm", "-fv", cid, check=False)
            return cid

        db = start(
            "--network-alias",
            HOSTS["meadowline"],
            "--network-alias",
            HOSTS["alder"],
            "-e",
            "POSTGRES_PASSWORD",
            POSTGRES,
            env={"POSTGRES_PASSWORD": secrets.token_hex(24)},
        )

        def sql(statement, dbname="bridge"):
            return docker(
                "exec",
                "-i",
                db,
                "psql",
                "-XqAt",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                "postgres",
                "-d",
                dbname,
                data=statement,
            )

        eventually(
            lambda: (
                docker(
                    "exec",
                    db,
                    "pg_isready",
                    "-h",
                    "127.0.0.1",
                    "-U",
                    "postgres",
                    check=False,
                ).returncode
                == 0
            )
        )
        for path in (key, cert):
            docker("cp", str(path), db + ":/tmp/" + path.name)
        docker(
            "exec",
            db,
            "sh",
            "-ec",
            "chown postgres /tmp/fixture.key && chmod 600 /tmp/fixture.key",
        )
        passwords = {
            cmd: secrets.token_hex(24)
            for cmd in ("api", "worker", "migrate", "retention")
        }
        sql(
            f"""
            ALTER SYSTEM SET ssl_cert_file='/tmp/fixture.crt';
            ALTER SYSTEM SET ssl_key_file='/tmp/fixture.key';
            ALTER SYSTEM SET ssl='on';
            SELECT pg_reload_conf();
            CREATE ROLE db_flow NOLOGIN;
            CREATE ROLE db_queue NOLOGIN;
            CREATE ROLE bridge_migrator LOGIN PASSWORD '{passwords["migrate"]}';
            GRANT db_queue,db_flow TO bridge_migrator;
            CREATE ROLE db_api LOGIN PASSWORD '{passwords["api"]}';
            CREATE ROLE db_worker {"NOLOGIN" if dedicated else "LOGIN"} PASSWORD '{passwords["worker"]}';
            CREATE ROLE db_dispatch {"LOGIN" if dedicated else "NOLOGIN"} PASSWORD '{passwords["retention"]}';
            CREATE DATABASE bridge OWNER bridge_migrator;
        """,
            "postgres",
        )
        sql("create extension vector")
        eventually(lambda: sql("show ssl") == "on")

        def launch(image, cmd, scope=profile):
            return start(
                "--init",
                "--read-only",
                "--cap-drop=ALL",
                "--security-opt",
                "no-new-privileges",
                "--mount",
                f"type=bind,src={cert},dst=/app/rds.pem,readonly",
                "-e",
                "PROFILE",
                "-e",
                "DB_PASSWORD",
                "-e",
                "DB_HOST",
                "-e",
                "AWS_REGION",
                image,
                cmd,
                env={
                    "PROFILE": scope,
                    "DB_PASSWORD": passwords[cmd],
                    "DB_HOST": HOSTS[scope],
                    "AWS_REGION": "eu-west-1" if scope == "alder" else "us-east-1",
                },
            )

        def stop_services(*containers):
            docker("stop", "--time", "30", *containers)
            for cid in containers:
                # Accept clean shutdown or the default SIGTERM exit, never SIGKILL.
                status = docker("wait", cid)
                if status not in {"0", "143"}:
                    raise RuntimeError(f"Unexpected shutdown status {status}")

        def finish(cid, code, reason=""):
            eventually(
                lambda: docker("inspect", "-f", "{{.State.Running}}", cid) == "false"
            )
            if docker("wait", cid) != str(code) or (
                reason and reason not in docker("logs", cid, check=False).stderr
            ):
                raise RuntimeError(f"Expected container exit {code} {reason}")

        def api(image):
            cid = launch(image, "api")
            eventually(
                lambda: (
                    docker(
                        "exec",
                        cid,
                        "python",
                        "-c",
                        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready',timeout=3)",
                        check=False,
                    ).returncode
                    == 0
                )
            )
            assert docker("inspect", "-f", "{{.Image}}", cid) == image
            return cid

        finish(launch(candidate, "migrate"), 0)
        assert sql("select version_num from alembic_version") == "0010"
        assert (
            sql(
                "select count(*) from pg_roles where rolname in ('bridge_migrator','db_api','db_worker','db_dispatch') and (rolsuper or rolbypassrls or rolcreatedb or rolcreaterole)"
            )
            == "0"
        )
        assert sql("select has_schema_privilege('db_queue','bridge','CREATE')") == "f"
        if dedicated:
            # No tenant pin yet. The ready endpoint must reject this installation.
            unbound = launch(candidate, "api")
            eventually(
                lambda: (
                    docker(
                        "exec",
                        unbound,
                        "python",
                        "-c",
                        "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/live')",
                        check=False,
                    ).returncode
                    == 0
                )
            )
            assert (
                docker(
                    "exec",
                    unbound,
                    "python",
                    "-c",
                    "import http.client as h;c=h.HTTPConnection('127.0.0.1',8000);c.request('GET','/ready');print(c.getresponse().status)",
                )
                == "503"
            )
            stop_services(unbound)
            sql("""insert into bridge.tenants(name) values('Alder Quay Logistics');
               insert into b1.installations(tenant,region) select id,'eu-west-1' from bridge.tenants;
               insert into b1.deployment(tenant) select id from bridge.tenants;""")
            finish(launch(candidate, "migrate"), 0)
            service = api(candidate)
            retention = launch(candidate, "retention")
            eventually(
                lambda: (
                    sql(
                        "select count(*) from pg_stat_activity a join pg_stat_ssl s using(pid) where a.usename='db_dispatch' and s.ssl and a.state='idle'"
                    )
                    != "0"
                )
            )
            assert (
                sql(
                    "select has_function_privilege('db_dispatch','b1.simulate(uuid,text,text,text)','EXECUTE')"
                )
                == "f"
            )
            assert docker("inspect", "-f", "{{.State.Running}}", retention) == "true"
            stop_services(service, retention)
            print(
                "Alder restricted TLS bootstrap, missing pin denial, readiness and retention passed"
            )
            return
        token = secrets.token_hex(32)
        sql(f"""insert into bridge.tenants(name) values('Meadowline Retail');
          insert into bridge.principals(name) values('release-source');
          insert into bridge.memberships select t.id,p.id,'source','{hashlib.sha256(token.encode()).hexdigest()}'
            from bridge.tenants t cross join bridge.principals p;
          insert into bridge.sources select tenant,'relay',principal from bridge.memberships;""")

        def exercise(image, mode):
            service = api(image)
            worker = launch(image, "worker")
            # A replay can return an already completed job before the worker connects.
            eventually(
                lambda: (
                    sql(
                        "select count(distinct a.usename) from pg_stat_activity a join pg_stat_ssl s using(pid) where a.usename in ('db_api','db_worker') and s.ssl"
                    )
                    == "2"
                )
            )
            receipt = docker(
                "exec", "-i", service, "python", "-c", PROBE, data=token + " " + mode
            )
            assert json.loads(receipt)["incident_id"]
            assert (
                sql(
                    "select count(distinct a.usename) from pg_stat_activity a join pg_stat_ssl s using(pid) where a.usename in ('db_api','db_worker') and s.ssl"
                )
                == "2"
            )
            assert sql("select count(*) from bridge.jobs") == "1"
            stop_services(service, worker)
            return receipt

        receipt = exercise(candidate, "create")
        assert exercise(candidate, "replay") == receipt
        docker(
            "exec",
            db,
            "pg_dump",
            "-U",
            "postgres",
            "-Fc",
            "-d",
            "bridge",
            "-f",
            "/tmp/release.dump",
        )
        sql(
            "alter database bridge rename to before_restore; create database bridge owner bridge_migrator;",
            "postgres",
        )
        docker(
            "exec",
            db,
            "pg_restore",
            "--exit-on-error",
            "--single-transaction",
            "-U",
            "postgres",
            "-d",
            "bridge",
            "/tmp/release.dump",
        )
        assert exercise(candidate, "replay") == receipt
        finish(launch(candidate, "api", "alder"), 1, "Deployment profile mismatch")
        assert exercise(previous, "replay") == receipt
        print(
            "Shared restricted TLS bootstrap, restart, restore, failed rollout and prior image rollback passed"
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")

    def identity(tag):
        return docker("image", "inspect", "-f", "{{.Id}}", tag)

    current, old = map(identity, sys.argv[1:])
    assert current != old
    assert (
        docker(
            "image",
            "inspect",
            "-f",
            '{{index .Config.Labels "org.opencontainers.image.revision"}}',
            old,
        )
        == PRIOR
    )
    for name in HOSTS:
        drill(current, old, name)
