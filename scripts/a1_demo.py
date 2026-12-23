"""Synthetic duty-lead replay. No live ticket traffic or real human decision."""

import hmac
import json
import sys
import time
from datetime import UTC, datetime

from demo import body, call, env
from rag_demo import upload


def signed(event):
    payload = {
        **event,
        "occurred_at": datetime.fromisoformat(event["occurred_at"])
        .astimezone(UTC)
        .isoformat(),
    }
    signature = hmac.digest(
        env["A1_SIGNING_KEY"].encode(),
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode(),
        "sha256",
    ).hex()
    return call("/v1/incidents", event=event, extra={"X-A1-Signature": signature})


def wait(root, expected):
    for _ in range(60):
        code, data = call(root + "/workflow", "A_READER")
        if code == 200 and data["state"] == expected:
            return data
        time.sleep(1)
    raise RuntimeError("A1 state deadline " + expected)


def main():
    resume = "--resume" in sys.argv
    for _ in range(60):
        try:
            if call("/ready")[0] == 200:
                break
        except OSError:
            pass
        time.sleep(1)
    if not resume:
        upload(
            "checkout.md",
            "Possible cause: checkout timeout after connection exhaustion",
        )
        upload("events.txt", "checkout timeout observed", "log")
    for verdict, terminal in [("approve", "completed"), ("reject", "rejected")]:
        event = {**body, "event_id": "a1-" + verdict, "description": "checkout timeout"}
        assert call("/v1/incidents", event=event)[0] == 403
        code, receipt = signed(event)
        assert code == (200 if resume else 202)
        assert signed(event) == (200, receipt)
        root = "/v1/incidents/" + receipt["incident_id"]
        waiting = wait(root, "waiting")
        assert waiting["operation"] is None and waiting["reference"] is None
        assert call(receipt["status_url"])[1]["state"] == "succeeded"
        finding = call(root + "/findings", "A_READER")[1]
        assert len(finding["citations"]) == 2
        p = call(root + "/proposal", "A_LEAD")[1]
        assert p["action"]["destination"] == "MEADOW-1"
        assert all(cid in p["action"]["body"] for cid in finding["citations"])
        print(
            "Signed duplicate / fixture findings / interrupted",
            receipt["incident_id"],
            p["digest"],
        )
        if not resume:
            continue
        request = {**p, "decision": verdict, "reason": "Synthetic duty lead tabletop"}
        assert call(root + "/decisions", "A_READER", request)[0] == 403
        assert call(root + "/decisions", "A_LEAD", request)[0] == 201
        assert call(root + "/decisions", "A_LEAD", request)[0] == 200
        result = wait(root, terminal)
        assert result["verdict"] == verdict
        if verdict == "approve":
            assert result["reference"] == "recording/" + result["operation"]
        else:
            assert result["reference"] is None and result["operation"] is None
        print(
            "Synthetic review",
            terminal,
            result["reference"],
            [h["state"] for h in result["history"]],
        )


if __name__ == "__main__":
    main()
