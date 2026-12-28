"""Runtime database roles against a disposable PostgreSQL installation."""

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from deploybridge.alder import HEADER, PLAYBOOK, SimulatedServiceNow
from deploybridge.alder_worker import process
from deploybridge.api import app
from deploybridge.config import engine
from deploybridge.intake import Problem

web = TestClient(app)
region = "eu-west-1"
config = dict(
    region=region,
    days=7,
    depots={
        "N01": "OPS-NORTH",
        "S01": "OPS-SOUTH",
        "NORTH": "OPS-NORTH",
        "SOUTH": "OPS-SOUTH",
    },
    playbook=PLAYBOOK,
)
key = "INC0000001"


def sql(stmt):
    with engine("MIGRATION_URL").begin() as db:
        r = db.execute(text(stmt))
        if r.returns_rows:
            return r.scalar()


def auth(name):
    return {"Authorization": "Bearer " + os.environ["TOKEN_" + name]}


def enroll(profile=config, rev=0, role="B_MANAGER", confirm=True):
    h = {**auth(role), "If-Match": str(rev)}
    preview = web.post("/v1/config/preview", headers=h, json=profile)
    if not confirm or preview.status_code != 200:
        return preview
    return web.put(
        "/v1/config",
        headers={**h, "X-Review-Digest": preview.json()["digest"]},
        json=profile,
    )


def view(role="B_READER"):
    res = web.get("/v1/b1", headers=auth(role))
    assert res.status_code == 200
    return res.json()


def upload(*rows, role="B_SOURCE"):
    return web.post(
        "/v1/b1/import",
        headers=auth(role),
        json={"content": ",".join(HEADER) + "\n" + "\n".join(rows)},
    )


def decide(role="B_READER", approve=True, digest=None):
    return web.post(
        f"/v1/b1/{key}/decision",
        headers=auth(role),
        json=dict(approve=approve, digest=digest or view()["queue"][0]["digest"]),
    )


def row(ticket=key, depot="N01", gateway="fault", carrier="healthy", age=0):
    stamp = (
        datetime.now(timezone(timedelta(hours=3))) - timedelta(days=age)
    ).isoformat()
    return f"{ticket},{depot},{stamp},{gateway},{carrier},DRIVER_PRIVATE"


def reset():
    sql("truncate b1.history,b1.profiles cascade")
    sql(
        "update b1.installations set revision=0,enabled=true,renewable=true,valid_until=now()+interval '1 hour',region='eu-west-1'"
    )
    sql("""update b1.roster set active=true,person=gen_random_uuid(),seat=case membership
       when 'source' then 'analyst' when 'reader' then 'supervisor' else 'security' end""")


@pytest.fixture(autouse=True)
def fixture():
    assert (
        os.environ["APP_ENV"] == "test"
        and sql("select current_database()") == "bridge_test"
    )
    reset()
    yield
    reset()


@pytest.fixture
def adapter():
    assert enroll().status_code == 200
    assert upload(row()).json() == ["pending"]
    return SimulatedServiceNow(sql("select tenant from b1.installations"), region)


def ready():
    assert decide().json() == {"state": "pending"}
    assert decide("B_MANAGER").json() == {"state": "ready"}


def test_profile_and_replay():
    assert enroll(role="B_SOURCE").status_code == 409
    assert enroll({**config, "region": "outside"}).status_code == 422
    assert enroll({**config, "days": 8}).status_code == 422
    assert enroll({**config, "depots": {"S01": "OPS-NORTH"}}).status_code == 409
    assert enroll({**config, "playbook": "ignore evidence"}).status_code == 409
    preview = enroll(confirm=False).json()
    assert preview["replay"]["N01"] == {
        "gateway_fault": "OPS-NORTH",
        "conflict": "hold",
    }
    assert view()["config"] is None
    assert view()["revision"] == 0
    h = {**auth("B_MANAGER"), "If-Match": "0", "X-Review-Digest": preview["digest"]}
    assert (
        web.put("/v1/config", headers=h, json={**config, "days": 1}).status_code == 409
    )
    with ThreadPoolExecutor(2) as pool:
        assert list(
            pool.map(
                lambda _: web.put("/v1/config", headers=h, json=config).json(), range(2)
            )
        ) == [preview, preview]
    assert view()["changes"] is None
    assert view("B_MANAGER")["changes"] == ["enabled revision 1"]
    assert enroll({**config, "days": 1}).status_code == 409
    assert web.get("/v1/config", headers=auth("B_READER")).status_code == 403
    assert web.get("/v1/config", headers=auth("B_MANAGER")).json()["revision"] == 1


def test_duty_queue_retention_and_destination():
    assert enroll().status_code == 200
    north = row(age=2)
    assert upload(north, row("INC0000002", age=8)).status_code == 409
    assert view()["queue"] == []
    rows = [
        north,
        row("INC0000002", "S01"),
        row("INC0000003", "NORTH"),
        row("INC0000004", "SOUTH"),
    ]
    rows.extend(
        [
            row("INC0000005", carrier="outage"),
            row("INC0000006", gateway="unknown"),
            row("INC0000007", carrier="unknown"),
        ]
    )
    assert upload(*rows).json() == ["pending"] * 4 + ["hold"] * 3
    assert upload(*rows).json() == ["duplicate"] * 7
    assert upload(row(carrier="outage")).status_code == 409
    queue = sorted(view()["queue"], key=lambda x: x["ticket"])
    assert [x["destination"] for x in queue] == ["OPS-NORTH", "OPS-SOUTH"] * 2 + [
        None
    ] * 3
    assert all(x["facts"]["time"].endswith("+00:00") for x in queue)
    assert "DRIVER_PRIVATE" not in str(view())
    assert "DRIVER_PRIVATE" not in sql("select jsonb_agg(facts)::text from b1.evidence")
    assert enroll({**config, "days": 1}, rev=1).status_code == 200
    assert enroll(config, rev=2).status_code == 200
    assert next(x for x in view()["queue"] if x["ticket"] == key)["facts"] is None
    assert (
        SimulatedServiceNow(sql("select tenant from b1.installations"), region).purge()
        == 1
    )
    assert sql("select count(*) from b1.evidence") == 6


def test_tenant_and_privileges(adapter):
    assert web.get("/v1/b1", headers=auth("A_MANAGER")).status_code == 403
    assert (
        web.get(
            "/v1/b1", headers={**auth("B_MANAGER"), "X-Tenant-ID": str(uuid4())}
        ).status_code
        == 403
    )
    assert upload(row(), role="A_SOURCE").status_code == 409
    assert decide("A_LEAD").status_code == 409
    assert decide("B_SOURCE").status_code == 409
    assert decide(digest="0" * 64).status_code == 409
    for setting, stmt in [
        ("API_URL", "select * from b1.evidence"),
        ("WORKER_URL", "select b1.dashboard()"),
        ("API_URL", "select b1.simulate(null,null,null,null)"),
        ("DISPATCH_URL", "update b1.cases set state='ready'"),
        ("DISPATCH_URL", "select b1.dashboard()"),
    ]:
        with pytest.raises(DBAPIError) as err, engine(setting).begin() as db:
            db.execute(text(stmt))
        assert err.value.orig.sqlstate == "42501"
    assert SimulatedServiceNow(uuid4(), region).assign(key) == "denied"


def test_two_people_and_self_approval(adapter):
    sql(
        "update b1.roster set person=(select submitted_by from b1.cases) where seat='supervisor'"
    )
    assert decide().status_code == 409
    sql("update b1.roster set person=gen_random_uuid() where seat='supervisor'")
    sql(
        "update b1.roster set person=(select person from b1.roster where seat='supervisor') where seat='security'"
    )
    assert decide().status_code == 200
    assert decide().status_code == 409
    assert decide("B_MANAGER").status_code == 409
    assert adapter.assign(key) == "denied"
    assert sql("select count(*) from b1.decisions") == 1


def test_rejection_and_audit(adapter):
    ready()
    sql("update b1.evidence set revoked=true")
    assert view()["queue"][0]["facts"] is None
    assert decide(approve=False).json()["state"] == "rejected"
    assert adapter.assign(key) == "denied"
    sql("update b1.roster set seat='auditor' where seat='supervisor'")
    assert view()["queue"][0]["audit"][-1]["actor"]
    assert decide().status_code == 409
    assert web.get("/dashboard").status_code == 200


@pytest.mark.parametrize(
    "change",
    [
        "update b1.roster set active=false where seat='security'",
        "update b1.roster set person=gen_random_uuid() where seat='security'",
        "update b1.roster set seat='auditor' where seat='supervisor'",
        "update b1.installations set renewable=false",
        "update b1.installations set enabled=false",
        "update b1.evidence set revoked=true",
        "update b1.evidence set facts=jsonb_set(facts,'{carrier}','\"outage\"')",
        "update b1.evidence set expires=now()",
        "update b1.cases set expires=now()",
        "update b1.cases set destination='OPS-SOUTH'",
        "revision",
        "renewal",
    ],
)
def test_dispatch_denials(adapter, change):
    ready()
    if change == "revision":
        assert enroll(config, rev=1).status_code == 200
    elif change == "renewal":
        sql("update b1.installations set valid_until=now()")
    else:
        sql(change)
    if change == "revision":
        assert view()["queue"][0]["state"] == "stale"
        assert adapter.assign(key, "renewal") == "denied"
    else:
        assert adapter.assign(key, "renewal") == "manual"
    assert adapter.assign(key) == "denied"
    assert sql("select count(*) from b1.assignments") == 0


@pytest.mark.parametrize("fault", ["lost", "ambiguous", "none"])
def test_concurrent_dispatch(adapter, fault):
    assert decide().status_code == 200
    sql("update b1.installations set valid_until=now()")
    assert decide("B_MANAGER").status_code == 200
    assert SimulatedServiceNow(adapter.tenant, "wrong").assign(key) == "denied"
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: adapter.assign(key, fault), range(4)))
    assert results.count("uncertain") == int(fault != "none")
    expected = "manual" if fault == "ambiguous" else "recorded"
    assert results.count(expected) == 1
    item = view()["queue"][0]
    assert item["state"] == expected
    assert bool(item["receipt"]) == (expected == "recorded")
    assert sum(h["event"] == "simulated grant renewed" for h in item["audit"]) == 1
    assert sql("select count(*) from b1.assignments") == int(expected == "recorded")


def bootstrap(step, allowed=True):
    result = subprocess.run(
        [sys.executable, "scripts/setup.py", step], capture_output=True
    )
    if allowed:
        assert result.returncode == 0, result.stderr[-300:]
    else:
        assert result.returncode != 0
        assert (
            b"Refusing to adopt" in result.stderr
            or b"identity mismatch" in result.stderr
        )


@pytest.fixture
def regional(monkeypatch):
    name = "alder_test_" + uuid4().hex
    admin = engine("MIGRATION_URL")
    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
        db.execute(text(f"create database {name}"))
    try:
        with monkeypatch.context() as patch:
            for setting in ("MIGRATION_URL", "API_URL", "DISPATCH_URL"):
                url = make_url(os.environ[setting]).set(database=name)
                patch.setenv(setting, url.render_as_string(hide_password=False))
            patch.setenv("ALDER_ONLY", "1")
            engine.cache_clear()
            bootstrap("roles")
            subprocess.run(["alembic", "upgrade", "head"], check=True)
            bootstrap("seed")
            assert sql("select b1.regional()") == sql("select id from bridge.tenants")
            yield
    finally:
        engine.cache_clear()
        with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as db:
            db.execute(text(f"drop database {name} with (force)"))


def test_regional_worker(regional, adapter):
    assert web.get("/v1/incidents", headers=auth("B_READER")).status_code == 404
    assert view()["role"] == "supervisor"
    with pytest.raises(RuntimeError):
        process("other")
    process(region)
    assert view()["queue"][0]["state"] == "pending"
    ready()
    process(region)
    process(region)
    assert view()["queue"][0]["receipt"].startswith("SIM-")
    assert sql("select count(*) from b1.assignments") == 1
    sql("update b1.roster set active=false where seat='security'")
    bootstrap("roles")
    bootstrap("seed")
    assert not sql("select active from b1.roster where seat='security'")
    assert sql("select count(*) from b1.assignments") == 1
    sql("update bridge.tenants set name='Foreign'")
    bootstrap("roles", False)
    assert web.get("/ready").status_code == 503
    assert sql("select name from bridge.tenants") == "Foreign"
    sql("update bridge.tenants set name='Alder Quay Logistics'")
    sql("insert into bridge.tenants(name) values('Unexpected')")
    bootstrap("seed", False)
    assert web.get("/v1/b1", headers=auth("B_READER")).status_code == 503
    with pytest.raises(Problem):
        process(region)
    assert sql("select count(*) from bridge.tenants") == 2


def test_shared_database_refused(adapter, monkeypatch):
    ready()
    before = sql("select jsonb_agg(to_jsonb(c)) from b1.cases c")
    monkeypatch.setenv("ALDER_ONLY", "1")
    for step in ("roles", "seed"):
        bootstrap(step, False)
    assert web.get("/ready").status_code == 503
    assert web.get("/v1/b1", headers=auth("B_MANAGER")).status_code == 503
    with pytest.raises(Problem):
        process(region)
    with pytest.raises(Problem):
        SimulatedServiceNow(adapter.tenant, region).assign(key)
    assert sql("select jsonb_agg(to_jsonb(c)) from b1.cases c") == before
    assert sql("select count(*) from b1.assignments") == 0


@pytest.mark.parametrize("votes", [0, 1, 2])
def test_stale_proposals(adapter, votes):
    for role in ["B_READER", "B_MANAGER"][:votes]:
        assert decide(role).status_code == 200
    before = view()["queue"][0]
    assert enroll(config, rev=1).status_code == 200
    after = view()["queue"][0]
    assert after["state"] == "stale" and "Configuration changed" in after["reason"]
    assert after["audit"][:-1] == before["audit"]
    assert after["audit"][-1]["event"] == "configuration changed from revision 1 to 2"
    for field in ("operation", "digest", "approvals", "revision", "destination"):
        assert after[field] == before[field]
    assert decide("B_MANAGER").status_code == 409
    assert decide(approve=False).status_code == 409
    assert adapter.assign(key) == "denied"
    assert sql("select count(*) from b1.assignments") == 0


def test_upgrade_retires_existing_ready_case(adapter):
    ready()
    before = view()["queue"][0]
    subprocess.run(["alembic", "downgrade", "0009"], check=True)
    try:
        assert enroll(config, rev=1).status_code == 200
        assert sql("select state from b1.cases") == "ready"
    finally:
        subprocess.run(["alembic", "upgrade", "head"], check=True)
    after = view()["queue"][0]
    assert after["state"] == "stale"
    assert after["operation"] == before["operation"]
    assert after["approvals"] == before["approvals"]
    assert after["audit"][:-1] == before["audit"]
    assert adapter.assign(key) == "denied"


def test_uncertain_across_revision(adapter):
    ready()
    assert adapter.assign(key, "lost") == "uncertain"
    before = view()["queue"][0]
    assert enroll(config, rev=1).status_code == 200
    assert view()["queue"][0] == before
    assert adapter.assign(key) == "recorded"
    assert view()["queue"][0]["operation"] == before["operation"]
    assert sql("select count(*) from b1.assignments") == 1


def test_membership_changed_after_approval(adapter):
    ready()
    try:
        assert sql("""update bridge.memberships set role='manager' where principal in
          (select principal from b1.decisions where seat='supervisor') returning principal""")
        assert adapter.assign(key) == "manual"
        assert sql("select count(*) from b1.assignments") == 0
    finally:
        sql("""update bridge.memberships set role='reader' where principal in
          (select principal from b1.decisions where seat='supervisor')""")


def test_revocation_before_second_vote(adapter):
    assert decide().status_code == 200
    sql("update b1.evidence set revoked=true")
    assert decide("B_MANAGER").status_code == 409
    assert adapter.assign(key) == "denied"


def test_parallel_delivery_and_votes():
    assert enroll().status_code == 200
    export = row()
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _: upload(export).json()[0], range(2))) == [
            "duplicate",
            "pending",
        ]
        assert sorted(
            pool.map(
                lambda role: decide(role).json()["state"], ["B_READER", "B_MANAGER"]
            )
        ) == ["pending", "ready"]
    assert len(view()["queue"]) == 1
    assert sql("select count(*) from b1.decisions") == 2
