"""Run on an isolated, seeded bridge_test database only."""

import os
import sys
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import text

from deploybridge.alder import HEADER, PLAYBOOK, SimulatedServiceNow
from deploybridge.api import app
from deploybridge.config import engine

client = TestClient(app)
spec = dict(
    region="eu-west-1",
    days=7,
    depots={
        "NORTH": "OPS-NORTH",
        "N01": "OPS-NORTH",
        "S01": "OPS-SOUTH",
        "SOUTH": "OPS-SOUTH",
    },
    playbook=PLAYBOOK,
)
ticket = "INC9000001"


def auth(role):
    return {"Authorization": "Bearer " + os.environ["TOKEN_B_" + role]}


def check(response):
    assert response.status_code == 200, response.status_code
    return response.json()


def view():
    return check(client.get("/v1/b1", headers=auth("READER")))["queue"][0]


def main():
    if os.environ["APP_ENV"] != "test":
        raise RuntimeError("disposable test installation required")
    with engine("MIGRATION_URL").begin() as db:
        if db.scalar(text("select current_database()")) != "bridge_test":
            raise RuntimeError("wrong database")
        tenant = db.execute(text("select tenant from b1.installations")).scalar_one()
        if not sys.argv[1:]:
            db.execute(
                text(
                    "update b1.installations set valid_until=now()+interval '5 minutes' where tenant=:t"
                ),
                dict(t=tenant),
            )
    adapter = SimulatedServiceNow(tenant, spec["region"])
    if sys.argv[1:] == ["--resume"]:
        before = view()
        assert (
            before["ticket"] == ticket
            and before["state"] == "uncertain"
            and not before["receipt"]
        )
        assert adapter.assign(ticket) == "recorded"
        assert adapter.assign(ticket) == "denied"
        after = view()
        assert after["operation"] == before["operation"] and after[
            "receipt"
        ].startswith("SIM-")
        assert sum(x["event"] == "simulated grant renewed" for x in after["audit"]) == 1
        with engine("MIGRATION_URL").begin() as db:
            assert db.scalar(text("select count(*) from b1.assignments")) == 1
        print(
            "B1 restart: one simulated assignment, one renewal, stable operation, duplicate denied"
        )
        return
    headers = {**auth("MANAGER"), "If-Match": "0"}
    preview = check(client.post("/v1/config/preview", headers=headers, json=spec))
    assert preview["config"] == spec
    check(
        client.put(
            "/v1/config",
            headers={**headers, "X-Review-Digest": preview["digest"]},
            json=spec,
        )
    )
    export = (
        ",".join(HEADER)
        + "\n"
        + ticket
        + ",N01,"
        + datetime.now(UTC).isoformat()
        + ",fault,healthy,masked"
    )
    for expected in ["pending", "duplicate"]:
        assert check(
            client.post(
                "/v1/b1/import", headers=auth("SOURCE"), json={"content": export}
            )
        ) == [expected]
    item = view()
    assert item["destination"] == "OPS-NORTH"
    for role, expected in [("READER", "pending"), ("MANAGER", "ready")]:
        if role == "MANAGER":
            with engine("MIGRATION_URL").begin() as db:
                db.execute(
                    text(
                        "update b1.installations set valid_until=:expiry where tenant=:t"
                    ),
                    dict(expiry=datetime.now(UTC) - timedelta(seconds=1), t=tenant),
                )
        vote = check(
            client.post(
                "/v1/b1/" + ticket + "/decision",
                headers=auth(role),
                json={"digest": item["digest"], "approve": True},
            )
        )
        assert vote["state"] == expected
    assert adapter.assign(ticket, "lost") == "uncertain"
    print("B1 simulated response lost after assignment")


if __name__ == "__main__":
    main()
