"""Controlled HTTP only, with actual PostgreSQL transactions and runtime roles."""

import hmac
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import text
from test_rag import (  # noqa: F401
    action,
    auth,
    clean,
    client,
    count_rows,
    decision,
    start_a1,
    status,
    upload,
)

from deploybridge.config import engine
from deploybridge.dispatch import dispatch_once
from deploybridge.jsm import JSM, Permit, Target, remote_once


def sql(stmt, **args):
    with engine("MIGRATION_URL").begin() as db:
        r = db.execute(text(stmt), args)
        if r.returns_rows:
            return r.scalar_one()


def test_signed_webhook(monkeypatch):
    key = uuid4().hex
    monkeypatch.setenv("MEADOWLINE_RELAY_KEY", key)
    monkeypatch.setenv("MEADOWLINE_SOURCE_TOKEN", os.environ["TOKEN_A_SOURCE"])
    monkeypatch.setenv(
        "MEADOWLINE_TENANT", str(sql("select tenant from bridge.targets"))
    )
    body = json.dumps(
        dict(
            source="relay",
            service="checkout",
            severity="high",
            event_id="w1",
            description="slow",
            occurred_at="2026-01-10T10:00:00Z",
        )
    ).encode()

    def post(raw=body, delta=0, source="meadowline", alter=False, wrong=False):
        stamp = str(int(time.time()) + delta)
        sig = hmac.digest(
            key.encode(), f"v1.{source}.{stamp}.".encode() + raw, "sha256"
        ).hex()
        return client.post(
            "/v1/webhooks/" + source,
            content=raw + (b" " if alter else b""),
            headers={
                "X-Bridge-Time": stamp,
                "X-Bridge-Signature": "bad" if wrong else sig,
            },
        )

    for r in (
        post(alter=True),
        post(delta=-310),
        post(delta=400),
        post(source="other"),
        post(wrong=True),
    ):
        assert r.status_code == 401
    assert sql("select count(*) from bridge.jobs") == 0
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda _: post(), range(4)))
    assert sorted(r.status_code for r in rows) == [200, 200, 200, 202]
    assert len({r.json()["run_id"] for r in rows}) == 1
    assert post(body.replace(b"slow", b"lost")).status_code == 409
    assert sql("select count(*) from bridge.jobs") == 1
    monkeypatch.setenv("MEADOWLINE_SOURCE_TOKEN", os.environ["TOKEN_B_SOURCE"])
    assert post().status_code == 401


class Wire:
    def __init__(self):
        self.posts = []
        self.calls = []
        self.mode = "ok"
        self.comments = []

    def connect(self, host, timeout):
        assert host == "api.atlassian.com" and timeout <= 10
        return self

    def request(self, method, path, data, headers):
        self.calls.append((method, path))
        if path == self.identity:
            assert method == "GET" and data is None
            self.checked = headers["Authorization"]
            self.status = 403 if self.mode == "forbidden" else 200
            if self.mode == "timeout":
                raise TimeoutError()
            self.reply = {"accountId": "agent", "active": True}
            if self.mode == "mismatch":
                self.reply["accountId"] = "other"
            if self.mode == "missing":
                self.reply.pop("accountId")
            if self.mode == "inactive":
                self.reply["active"] = False
            if self.mode == "rotation":
                credential = json.loads(self.path.read_text())
                credential["token"] = uuid4().hex
                self.path.write_text(json.dumps(credential))
            return
        if method == "POST":
            assert self.checked == headers["Authorization"]
        assert path.startswith(self.prefix)
        assert headers["Authorization"].startswith("Basic ")
        self.status = 200
        if self.mode == "auth":
            self.status = 401
        elif self.mode == "rate" or (self.mode == "postrate" and method == "POST"):
            self.status = 429
        elif method == "POST":
            assert path == self.prefix + "/comment"
            payload = json.loads(data)
            assert payload["public"] is False
            self.posts.append(payload)
            self.status = 201
            self.reply = dict(payload, id="101", author={"accountId": "agent"})
            self.comments.append(self.reply)
            if self.mode == "lost":
                raise TimeoutError("sensitive transport details")
            if self.mode == "crash":
                raise SystemExit()
        elif path == self.prefix:
            self.reply = {
                "issueId": "123",
                "issueKey": "SHOP-7" if self.mode != "wrong" else "OTHER-1",
            }
        elif path.endswith("/comment/101"):
            self.reply = self.comments[0]
        else:
            assert path.endswith("/comment?start=0&limit=50")
            values = self.comments
            if self.mode == "duplicate":
                values = values * 2
            if self.mode in ("public", "body", "author"):
                values = [
                    dict(
                        values[0],
                        **{
                            "public": {"public": True},
                            "body": {"body": "x" + values[0]["body"]},
                            "author": {"author": {}},
                        }[self.mode],
                    )
                ]
            self.reply = dict(values=values, start=0, size=len(values), isLastPage=True)

    def getresponse(self):
        return self

    def getheader(self, key):
        return "31"

    def read(self, size):
        return json.dumps(self.reply).encode()

    def close(self):
        pass


@pytest.fixture
def sandbox(monkeypatch, tmp_path):
    cloud = uuid4()
    t = sql(
        "update bridge.targets set cloud=:c,issue='123',ticket='SHOP-7',account='agent' returning tenant",
        c=cloud,
    )
    try:
        root = start_a1(monkeypatch)
        p = action(root)
        a = p["action"]
        assert a["public"] is False and a["jsm"]["issue"] == "123"
        permit = Permit(
            tenant=t,
            target=Target(**a["jsm"]),
            operation=a["operation"],
            digest=p["digest"],
        )
        path = tmp_path / "credential"
        path.write_text(
            json.dumps(
                dict(
                    target=a["jsm"],
                    email="agent@example.invalid",
                    token=uuid4().hex,
                    expires=int(time.time()) + 500,
                    revoked=False,
                )
            )
        )
        wire = Wire()
        wire.path = path
        wire.identity = f"/ex/jira/{cloud}/rest/api/3/myself"
        wire.prefix = f"/ex/jira/{cloud}/rest/servicedeskapi/request/123"
        monkeypatch.setattr("deploybridge.jsm.HTTPSConnection", wire.connect)
        yield root, p, JSM(permit, path), wire
    finally:
        sql("update bridge.targets set cloud=null,issue=null,ticket=null,account=null")


def approve(root, p):
    assert decision(root, p).status_code == 201
    assert dispatch_once() == "uncertain"
    assert status(root)["operation"] == p["action"]["operation"]
    assert dispatch_once() is None


def test_remote_success(sandbox):
    root, p, c, w = sandbox
    for field, value in (
        ("public", True),
        ("operation", str(uuid4())),
        ("body", "replacement"),
        ("jsm", {}),
    ):
        assert (
            decision(root, {**p, "action": {**p["action"], field: value}}).status_code
            == 412
        )
    approve(root, p)
    with ThreadPoolExecutor(4) as pool:
        outcomes = list(pool.map(lambda _: remote_once(c), range(4)))
    assert outcomes.count("completed") == 1 and outcomes.count(None) == 3
    assert w.calls[:3] == [
        ("GET", w.prefix),
        ("GET", w.identity),
        ("POST", w.prefix + "/comment"),
    ]
    assert w.posts == [
        {
            "public": False,
            "body": p["action"]["body"]
            + "\n[DeployBridge:"
            + p["action"]["operation"]
            + "]",
        }
    ]
    assert w.calls[-1] == ("GET", w.prefix + "/comment/101")
    assert status(root)["reference"] == "jsm/101" and count_rows("comments") == 0
    assert client.get(root + "/workflow", headers=auth("B_READER")).status_code == 404
    assert remote_once(c) is None


@pytest.mark.parametrize("mode", ["lost", "crash", "rate", "postrate"])
def test_recovery(sandbox, mode):
    root, p, c, w = sandbox
    approve(root, p)
    w.mode = mode
    if mode == "crash":
        with pytest.raises(SystemExit):
            remote_once(c)
    else:
        assert remote_once(c) == "retry"
    assert status(root)["operation_state"] == "uncertain"
    if "rate" in mode:
        assert sql("select due>now()+interval '25 seconds' from a1.remote")
    assert remote_once(c) is None
    sql("update a1.remote set due=now()")
    w.mode = "ok"
    assert remote_once(c) == ("manual_review" if mode == "postrate" else "completed")
    assert len([x for x in w.calls if x[0] == "POST"]) == 1
    assert status(root)["operation"] == p["action"]["operation"]
    assert remote_once(c) is None


@pytest.mark.parametrize(
    "mode",
    [
        "public",
        "body",
        "author",
        "duplicate",
        "expired",
        "revoked",
        "auth",
        "wrong",
        "tenant",
        "destination",
    ],
)
def test_unverifiable(sandbox, mode):
    root, p, c, w = sandbox
    approve(root, p)
    w.mode = mode
    if mode in ("expired", "revoked"):
        data = json.loads(c.credential.read_text())
        data["expires" if mode == "expired" else "revoked"] = (
            0 if mode == "expired" else True
        )
        c.credential.write_text(json.dumps(data))
    if mode == "tenant":
        c.permit = c.permit.model_copy(update={"tenant": uuid4()})
        assert remote_once(c) is None and not w.calls
        assert sql("select epoch from a1.remote") == 0
        return
    if mode == "destination":
        c.permit = c.permit.model_copy(
            update={"target": c.permit.target.model_copy(update={"cloud": uuid4()})}
        )
    assert remote_once(c) == "manual_review"
    assert status(root)["reference"] is None and remote_once(c) is None
    if mode in ("expired", "revoked", "tenant", "destination"):
        assert not w.calls
    assert len(w.posts) == int(mode in ("public", "body", "author", "duplicate"))


@pytest.mark.parametrize("mode", ["reject", "expire", "evidence", "role", "route"])
def test_late_denial(sandbox, mode):
    root, p, c, w = sandbox
    if mode == "reject":
        assert decision(root, p, "reject").status_code == 201
        assert dispatch_once() == "rejected" and remote_once(c) is None
        assert not w.calls
        return
    approve(root, p)
    try:
        if mode == "expire":
            sql("update a1.proposals set expires=now()-interval '1 minute'")
        if mode == "evidence":
            assert upload(acl="manager").status_code == 201
        if mode == "role":
            actor = sql(
                "update bridge.memberships set role='reader' where role='lead' returning principal"
            )
        if mode == "route":
            sql("update bridge.targets set issue='555'")
        assert remote_once(c) == "manual_review" and not w.posts
        assert not sql("select posted_possible from a1.remote")
    finally:
        if mode == "role":
            sql("update bridge.memberships set role='lead' where principal=:p", p=actor)


def test_expired_dispatch_fence(sandbox):
    root, p, c, w = sandbox
    approve(root, p)
    args = dict(t=c.permit.tenant, k=c.permit.operation)
    with engine("DISPATCH_URL").begin() as db:
        assert db.scalar(text("select e from a1.claim_remote(:t,:k)"), args) == 1
    sql("update a1.remote set due=now()")
    with engine("DISPATCH_URL").begin() as db:
        assert db.scalar(text("select e from a1.claim_remote(:t,:k)"), args) == 2
        assert not db.scalar(text("select a1.begin_post(:t,:k,1)"), args)
        assert db.scalar(text("select a1.begin_post(:t,:k,2)"), args)
        assert not db.scalar(text("select a1.begin_post(:t,:k,2)"), args)
    sql("update a1.remote set due=now()")
    assert remote_once(c) == "manual_review" and not w.posts
    assert status(root)["operation_state"] == "uncertain"


def test_bounded_retry(sandbox):
    root, p, c, w = sandbox
    approve(root, p)
    w.mode = "rate"
    for outcome in ["retry", "retry", "retry", "manual_review"]:
        sql("update a1.remote set due=now()")
        assert remote_once(c) == outcome
    assert remote_once(c) is None and not w.posts
    assert status(root)["connector_fault"] == "rate"


@pytest.mark.parametrize(
    "mode", ["mismatch", "missing", "inactive", "forbidden", "timeout", "rotation"]
)
def test_identity_before_post(sandbox, mode):
    root, p, c, w = sandbox
    approve(root, p)
    w.mode = mode
    assert remote_once(c) == ("retry" if mode == "timeout" else "manual_review")
    assert w.calls == [("GET", w.prefix), ("GET", w.identity)]
    assert not w.posts and status(root)["reference"] is None
    assert sql("select posted_possible from a1.remote") == (mode == "rotation")
    if mode == "rotation":
        assert remote_once(c) is None
        assert all(method == "GET" for method, _ in w.calls)
