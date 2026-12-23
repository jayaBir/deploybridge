"""Use a dedicated empty Compose demo project with INVESTIGATION_MODE=rag."""

import sys
import time

from demo import body, call


def upload(name, content, kind="runbook"):
    status, data = call(
        "/v1/documents",
        "A_MANAGER",
        dict(
            name=name,
            content=content,
            kind=kind,
            service="checkout",
            observed_at=body["occurred_at"] if kind == "log" else None,
        ),
    )
    assert status == 201
    print(name, data["version"], data["model"])
    return data


def inspect(event, missing=False):
    status, receipt = call("/v1/incidents", event=event)
    assert status in (200, 202)
    path = "/v1/incidents/" + receipt["incident_id"] + "/findings"
    for _ in range(60):
        status, data = call(path, "A_READER")
        if status == 200:
            break
        time.sleep(1)
    assert status == 200 and data["insufficient"] == missing
    assert call(path, "B_READER")[0] == 404
    print(receipt["incident_id"], "abstained", missing, "foreign 404")
    if missing:
        assert not data["citations"]
        return
    assert len(data["citations"]) == 2
    for cid in data["citations"]:
        url = "/v1/evidence/" + cid
        status, p = call(url, "A_READER")
        assert status == 200 and call(url, "B_READER")[0] == 404
        assert (
            call("/v1/documents/" + p["document"], "A_READER")[1]["version"]
            == p["version"]
        )
        assert p["body"] in (
            "Possible cause: checkout timeout after queue saturation",
            "checkout timeout observed",
            "Possible cause: checkout timeout after connection exhaustion",
        )
        print(p["name"], p["version"], p["start_pos"], p["end_pos"], p["body"])


def main():
    for _ in range(60):
        try:
            if call("/ready")[0] == 200:
                break
        except OSError:
            pass
        time.sleep(1)
    event = {**body, "event_id": "rag-1", "description": "checkout timeout"}
    if "--verify" not in sys.argv:
        upload("checkout.md", "Possible cause: checkout timeout after queue saturation")
        upload("events.txt", "checkout timeout observed", "log")
        inspect(event)
        inspect({**event, "event_id": "rag-2", "service": "missing"}, True)
        assert (
            upload(
                "checkout.md",
                "Possible cause: checkout timeout after connection exhaustion",
            )["version"]
            == 2
        )
    inspect({**event, "event_id": "rag-3"})


if __name__ == "__main__":
    main()
