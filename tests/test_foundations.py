import os
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from deploybridge.api import app
from deploybridge.cloud import check_login
from deploybridge.config import engine
from deploybridge.worker import claim, transition


@pytest.fixture(autouse=True)
def clean():
    assert os.environ["APP_ENV"] == "test"
    with engine("MIGRATION_URL").begin() as db:
        assert db.scalar(text("select current_database()")) == "bridge_test"
        db.execute(text("truncate bridge.incidents cascade"))


def test_release_login_rejects_admin_and_incorrect_role():
    with engine("MIGRATION_URL").connect() as db:
        with pytest.raises(RuntimeError, match="Restricted database login"):
            check_login(db, db.scalar(text("select session_user")))
    with engine("API_URL").connect() as db:
        check_login(db, "db_api")
        with pytest.raises(RuntimeError, match="Restricted database login"):
            check_login(db, "db_worker")


def headers(who="A_SOURCE"):
    return {
        "Authorization": "Bearer " + os.environ["TOKEN_" + who],
        "Idempotency-Key": "delivery-1",
    }


body = dict(
    source="relay",
    event_id="sim-1",
    service="checkout",
    severity="high",
    occurred_at="2026-01-01T00:00:00Z",
    description="Synthetic timeout",
)
client = TestClient(app)


def submit(h=None, p=None):
    return client.post(
        "/v1/incidents",
        headers=headers() if h is None else h,
        json=body if p is None else p,
    )


def scalar(sql):
    with engine("MIGRATION_URL").connect() as db:
        return db.scalar(text(sql))


def admin(sql):
    with engine("MIGRATION_URL").begin() as db:
        db.execute(text(sql))


def test_authentication_and_validation():
    assert submit({}).status_code == 401
    assert submit({"Authorization": "Bearer invalid"}).status_code == 401
    assert submit(headers("A_READER")).status_code == 403
    assert submit(p={**body, "source": "other"}).status_code == 403
    assert submit({**headers(), "X-Tenant-ID": str(uuid4())}).status_code == 403
    assert submit(p={**body, "tenant": str(uuid4())}).status_code == 422
    assert submit().status_code == 202


def test_isolation_restart_pagination():
    result = submit().json()
    engine("API_URL").dispose()
    with TestClient(app) as fresh:
        path = "/v1/incidents/" + result["incident_id"]
        assert fresh.get(path, headers=headers("A_READER")).status_code == 200
        for endpoint in (path, result["status_url"]):
            assert fresh.get(endpoint, headers=headers("B_READER")).status_code == 404
        assert (
            fresh.get("/v1/incidents", headers=headers("B_READER")).json()["items"]
            == []
        )
        assert (
            submit(
                {**headers(), "Idempotency-Key": "two"}, {**body, "event_id": "sim-2"}
            ).status_code
            == 202
        )
        page = fresh.get("/v1/incidents?limit=1", headers=headers()).json()
        assert page["next_cursor"]
        following = fresh.get(
            "/v1/incidents?cursor=" + page["next_cursor"], headers=headers()
        ).json()
        assert following["items"][0]["id"] != page["items"][0]["id"]


def test_concurrent_replay_and_conflict():
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: submit(), range(4)))
    assert sorted(r.status_code for r in results) == [200, 200, 200, 202]
    assert len({r.json()["incident_id"] for r in results}) == 1
    assert submit(p={**body, "description": "Different"}).status_code == 409
    assert submit({**headers(), "Idempotency-Key": "alias"}).status_code == 200
    assert scalar("select count(*) from bridge.jobs") == 1
    assert (
        scalar("select count(*) from bridge.audit where event='incident_duplicate'")
        == 4
    )


def test_rollback_on_job_failure():
    admin("revoke insert (tenant,incident,correlation) on bridge.jobs from db_api")
    try:
        assert submit().status_code == 503
        for t in ("incidents", "deliveries", "jobs", "audit"):
            assert scalar("select count(*) from bridge." + t) == 0
    finally:
        admin("grant insert (tenant,incident,correlation) on bridge.jobs to db_api")


def test_direct_isolation_and_fk():
    submit()
    with engine("API_URL").connect() as db:
        with db.begin():
            assert not db.scalar(
                text(
                    "select rolbypassrls or rolsuper from pg_roles where rolname=current_user"
                )
            )
            assert db.scalar(text("select count(*) from bridge.incidents")) == 0
            db.execute(
                text("select set_config('bridge.token',:token,true)"),
                dict(token=os.environ["TOKEN_A_READER"]),
            )
            assert db.scalar(text("select count(*) from bridge.incidents")) == 1
        with db.begin():
            assert db.scalar(text("select count(*) from bridge.incidents")) == 0
    with pytest.raises(IntegrityError):
        admin("""insert into bridge.jobs(tenant,incident,correlation) select t.id,i.id,gen_random_uuid()
         from bridge.tenants t,bridge.incidents i where t.id<>i.tenant""")
    with engine("WORKER_URL").begin() as db, pytest.raises(ProgrammingError):
        db.execute(text("select * from bridge.incidents"))


def test_lease_recovery():
    result = submit().json()
    owners = [uuid4(), uuid4()]
    with ThreadPoolExecutor(2) as pool:
        claims = list(pool.map(claim, owners))
    assert sum(x is not None for x in claims) == 1
    i = next(i for i, x in enumerate(claims) if x)
    first = claims[i]
    assert first[1] == UUID(result["run_id"])
    assert transition(first, owners[i], "renew")
    engine("WORKER_URL").dispose()
    admin("update bridge.jobs set expires=now()-interval '1 second'")
    assert not transition(first, owners[i], "complete")
    assert claim(owners[1 - i]) is None
    admin("update bridge.jobs set due=now()")
    second = claim(owners[1 - i])
    assert second[2] > first[2]
    assert not transition(first, owners[i], "renew")
    assert not transition(first, owners[i], "complete")
    assert transition(second, owners[1 - i], "complete")
    assert (
        scalar("select result from bridge.jobs") == "Simulated investigation completed"
    )


def test_bounded_failure():
    submit()
    owner = uuid4()
    for attempt in range(1, 6):
        lease = claim(owner)
        assert transition(lease, owner, "retry")
        assert scalar("select attempt from bridge.jobs") == attempt
        assert claim(owner) is None
        admin("update bridge.jobs set due=now()")
    assert scalar("select state from bridge.jobs") == "failed"
    assert scalar("select count(*) from bridge.audit where event='job_failed'") == 1


def test_probes():
    assert client.get("/live").status_code == 200
    assert client.get("/ready").status_code == 200
    admin("revoke select on bridge.jobs from db_api")
    try:
        assert client.get("/ready").status_code == 503
        assert client.get("/live").status_code == 200
    finally:
        admin("grant select on bridge.jobs to db_api")


def test_audit_correlation_and_redaction(caplog):
    caplog.set_level("INFO", logger="deploybridge.lifecycle")
    accepted = submit()
    assert accepted.status_code == 202
    assert submit().status_code == 200
    owner = uuid4()
    lease = claim(owner)
    assert transition(lease, owner, "complete")
    assert scalar("select count(*) from bridge.audit") == 5
    assert scalar("select count(distinct correlation) from bridge.audit") == 2
    assert accepted.headers["X-Request-ID"] in caplog.text
    for event in (
        "incident_acceptance",
        "job_creation",
        "incident_duplicate",
        "job_claim",
        "job_completion",
    ):
        assert event in caplog.text
    assert body["description"] not in caplog.text
    assert os.environ["TOKEN_A_SOURCE"] not in caplog.text


def test_independent_sources_and_rollback_context():
    a = submit().json()
    b = submit(headers("B_SOURCE"))
    assert b.status_code == 202
    assert b.json()["incident_id"] != a["incident_id"]
    assert submit().json() == a
    assert scalar("select count(*) from bridge.incidents") == 2
    assert scalar("select count(*) from bridge.jobs") == 2
    with engine("API_URL").connect() as db:
        db.execute(
            text("select set_config('bridge.token',:token,true)"),
            {"token": os.environ["TOKEN_A_READER"]},
        )
        assert db.scalars(text("select id from bridge.incidents")).all() == [
            UUID(a["incident_id"])
        ]
        db.rollback()
        assert db.scalar(text("select count(*) from bridge.incidents")) == 0


def source_context(db):
    db.execute(
        text("select set_config('bridge.token', :token, true)"),
        {"token": os.environ["TOKEN_A_SOURCE"]},
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("state", "'succeeded'"),
        ("owner", "gen_random_uuid()"),
        ("expires", "now()"),
        ("epoch", "1"),
        ("attempt", "1"),
        ("result", "'forged'"),
        ("due", "now()"),
    ],
)
def test_execution_fields_are_queue_owned(field, value):
    with engine("API_URL").begin() as db:
        source_context(db)
        db.execute(
            text("""insert into bridge.incidents(tenant,source,event_id,fingerprint,payload)
            select tenant,source,'orphan','digest','{}' from bridge.identity()""")
        )
        with pytest.raises(ProgrammingError) as denied, db.begin_nested():
            db.execute(
                text(f"""insert into bridge.jobs(tenant,incident,correlation,{field})
                select tenant,id,gen_random_uuid(),{value} from bridge.incidents""")
            )
        assert denied.value.orig.sqlstate == "42501"
        row = db.execute(
            text("""insert into bridge.jobs(tenant,incident,correlation)
            select tenant,id,gen_random_uuid() from bridge.incidents
            returning state,owner,expires,epoch,attempt,result""")
        ).one()
        assert tuple(row) == ("pending", None, None, 0, 0, None)


@pytest.mark.parametrize(
    "assignment",
    [
        "owner=gen_random_uuid()",
        "expires=now()",
        "state='running',owner=gen_random_uuid()",
        "state='running',expires=now()",
    ],
)
def test_partial_leases_rejected(assignment):
    assert submit().status_code == 202
    with pytest.raises(IntegrityError) as invalid:
        admin("update bridge.jobs set " + assignment)
    assert invalid.value.orig.sqlstate == "23514"


def test_audit_pair_and_event_authority():
    first = submit().json()
    other = submit(
        {**headers(), "Idempotency-Key": "other"}, {**body, "event_id": "other"}
    ).json()
    statement = text("""insert into bridge.audit(tenant,incident,job,correlation,event)
        values (:tenant,:incident,:job,gen_random_uuid(),:event)""")
    values = dict(
        tenant=scalar("select tenant from bridge.jobs limit 1"),
        incident=first["incident_id"],
        job=other["run_id"],
        event="job_creation",
    )
    with engine("API_URL").begin() as db:
        source_context(db)
        with pytest.raises(IntegrityError) as mismatch, db.begin_nested():
            db.execute(statement, values)
        assert mismatch.value.orig.diag.constraint_name == "audit_job_incident"
        values["job"] = first["run_id"]
        with pytest.raises(ProgrammingError) as denied, db.begin_nested():
            db.execute(statement, {**values, "event": "job_completion"})
        assert denied.value.orig.sqlstate == "42501"
    with engine("MIGRATION_URL").begin() as db:
        db.execute(text("set local role db_queue"))
        with pytest.raises(ProgrammingError) as denied, db.begin_nested():
            db.execute(statement, values)
        assert denied.value.orig.sqlstate == "42501"


def test_same_tenant_different_registered_source():
    assert submit().status_code == 202
    with engine("MIGRATION_URL").connect() as db:
        db.execute(
            text("""insert into bridge.sources(tenant,name,principal)
            select tenant,'alternate',principal from bridge.memberships where role='reader'""")
        )
        with pytest.raises(IntegrityError) as mismatch, db.begin_nested():
            db.execute(
                text("""insert into bridge.deliveries(tenant,source,key,incident)
                select tenant,'alternate','wrong',id from bridge.incidents""")
            )
        assert mismatch.value.orig.diag.constraint_name == "delivery_source_incident"
