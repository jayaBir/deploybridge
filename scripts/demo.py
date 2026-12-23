"""Meadowline lifecycle smoke. Run twice around a service restart."""

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

env = dict(
    line.split("=", 1) for line in Path(".env").read_text().splitlines() if "=" in line
)
base = "http://127.0.0.1:" + os.getenv("API_PORT", "8000")
body = dict(
    source="relay",
    event_id="demo-checkout-1",
    service="checkout",
    severity="high",
    occurred_at="2026-01-01T00:00:00Z",
    description="Synthetic checkout timeout",
)


def call(path, who="A_SOURCE", event=None, extra=None):
    req = urllib.request.Request(
        base + path,
        data=None if event is None else json.dumps(event).encode(),
        headers={
            **(extra or {}),
            "Authorization": "Bearer " + env["TOKEN_" + who],
            "Content-Type": "application/json",
            "Idempotency-Key": (event or {}).get("event_id", "demo-1"),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def main():
    for _ in range(60):
        try:
            if call("/ready")[0] == 200:
                break
        except OSError:
            pass
        time.sleep(1)
    if "--verify" in sys.argv:
        page = call("/v1/incidents")[1]["items"]
        matches = [i for i in page if i["payload"]["event_id"] == body["event_id"]]
        assert len(matches) == 1
        status, job = call("/v1/incidents", event=body)
        assert status == 200 and job["incident_id"] == matches[0]["id"]
        assert call(job["status_url"])[1]["state"] == "succeeded"
        print("Restart verified: one persisted incident and completed job")
        return
    status, first = call("/v1/incidents", event=body)
    assert status == 202
    print("Authenticated intake", status, first)
    assert call("/v1/incidents", event=body) == (200, first)
    assert call("/v1/incidents", event={**body, "severity": "low"})[0] == 409
    assert call("/v1/incidents/" + first["incident_id"], "B_READER")[0] == 404
    print("Stable replay 200, conflicting replay 409, foreign incident 404")
    for _ in range(60):
        job = call(first["status_url"])[1]
        if job["state"] == "succeeded":
            assert job["result"] == "Simulated investigation completed"
            print("Simulated completion", job["id"])
            return
        time.sleep(1)
    raise RuntimeError("Worker completion deadline exceeded")


if __name__ == "__main__":
    main()
