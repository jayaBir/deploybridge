"""Synthetic, hosted-only database investigation and generation audit."""

import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from deploybridge.api import app
from deploybridge.investigate import investigate
from deploybridge.local_llm import MODEL as BASELINE
from deploybridge.local_llm import Decision, LocalLLM, resolve
from deploybridge.providers import MiniLM, ProviderError
from deploybridge.worker import claim

MODEL = {
    "0.5B": BASELINE,
    "1.5B": "Qwen/Qwen2.5-1.5B-Instruct-GGUF@91cad51170dc346986eccefdc2dd33a9da36ead9/Q4_K_M",
}[os.environ["TRIAL"]]


class Recorder(LocalLLM):
    revision = MODEL

    def __init__(self):
        super().__init__()
        self.responses = []
        self.context = None
        self.latency = []

    def request(self, payload):
        started = time.monotonic()
        result = super().request(payload)
        self.latency.append(round(time.monotonic() - started, 4))
        self.responses.append(result["choices"][0]["message"]["content"])
        return result

    def generate(self, context):
        self.context = context
        return super().generate(context)


def worksheet(report):
    rows = [
        "# Synthetic incident review",
        report["model"],
        "Reviewer ______   Date ______   Decision ______",
        "Mark each claim supported, unsupported or uncertain. Review citations and abstention separately. Input passages may have been excluded before inference. See qwen.json for source offsets and rejected attempts.",
    ]
    for case in report["cases"]:
        event = case["incident"]
        rows.append(
            f"### {case['split']} / {event['service']} / {event['description']} / {event['severity']} / {event['occurred_at']}"
        )
        for doc in case["inputs"]:
            rows.append(f"- {doc['kind']} / {doc['content']}")
        finding = case["finding"]
        for item in finding.get("claims", []):
            rows.append(
                f"- Published {item['kind']} / {item['quote']} / {item['citation']} / judgment ______"
            )
        result = (
            finding.get("error")
            or finding.get("abstention_reason")
            or "published claims"
        )
        rows.append(
            f"Outcome / {result}. Citations ______  Abstention ______  Notes ______"
        )
    return "\n\n".join(rows) + "\n"


def metrics(cases):
    answers = [c for c in cases if c["label"] == "answerable"]
    required = [c for c in cases if c["label"] != "answerable"]
    return dict(
        total=len(cases),
        answerable=len(answers),
        successful=sum(c["internal_match"] for c in answers),
        false_abstentions=sum(c["finding"].get("insufficient", False) for c in answers),
        required=len(required),
        abstained=sum(c["internal_match"] for c in required),
        errors=sum("error" in c["finding"] for c in cases),
        calls=sum(len(c["attempts"]) for c in cases),
    )


def main():
    assert os.environ.get("GITHUB_ACTIONS") == "true"
    env = dict(
        line.split("=", 1)
        for line in Path(".env").read_text().splitlines()
        if "=" in line
    )
    os.environ["APP_ENV"] = "test"
    for role in ["API", "WORKER"]:
        os.environ[role + "_URL"] = (
            f"postgresql+psycopg://db_{role.lower()}:{env[role + '_PASSWORD']}@127.0.0.1:55439/bridge"
        )
    smoke = LocalLLM().request(
        {
            "model": MODEL,
            "messages": [{"role": "user", "content": "Say OK"}],
            "max_tokens": 8,
            "temperature": 0,
        }
    )
    assert smoke["choices"][0]["message"]["content"].strip()
    print("Inference smoke passed", smoke["usage"])
    client = TestClient(app)

    def headers(role):
        return {"Authorization": "Bearer " + env["TOKEN_A_" + role]}

    encoder = MiniLM(Path(os.environ["MINILM_DIR"]))
    frozen = Path("evaluation/generation-v2.json").read_bytes().replace(b"\r\n", b"\n")
    digest = hashlib.sha256(frozen).hexdigest()
    assert digest == "fc4313926bab7987af4ceb4f2dc8e758c27bb38ef06046bdbc77d0c112f9d60a"
    held = Path("evaluation/generation-v3.json").read_bytes().replace(b"\r\n", b"\n")
    held_digest = hashlib.sha256(held).hexdigest()
    assert (
        held_digest
        == "2d8da2b4dd97a1264f65152943198c699daf1cc42bdccff14eb2523b3bd9ee9b"
    )
    assert len(json.loads(frozen)) == 9 and len(json.loads(held)) >= 30
    records = []
    for case, query, guide, log, label in [
        (
            "checkout",
            "checkout timeout",
            "Possible cause: checkout timeout after queue saturation",
            "checkout timeout observed",
            "development",
        ),
        *json.loads(frozen),
        *json.loads(held),
    ]:
        split = (
            "development"
            if not records
            else ("regression" if len(records) <= 9 else "frozen")
        )
        when = "2026-01-10T10:00:00Z"
        inputs = []
        for kind, body in [("runbook", guide), ("log", log)]:
            if body:
                doc = dict(
                    name=kind + ".txt",
                    kind=kind,
                    service=case,
                    content=body,
                    observed_at=when if kind == "log" else None,
                )
                assert (
                    client.post(
                        "/v1/documents", json=doc, headers=headers("MANAGER")
                    ).status_code
                    == 201
                )
                inputs.append(doc)
        event = dict(
            service=case,
            source="relay",
            event_id=case,
            description=query,
            severity="high",
            occurred_at=when,
        )
        receipt = client.post(
            "/v1/incidents",
            json=event,
            headers={**headers("SOURCE"), "Idempotency-Key": case},
        )
        assert receipt.status_code == 202
        owner = uuid4()
        lease = claim(owner)
        assert str(lease[1]) == receipt.json()["run_id"]
        model = Recorder()
        start = time.monotonic()
        try:
            assert investigate(lease, owner, encoder, model)
            finding = client.get(
                "/v1/incidents/" + receipt.json()["incident_id"] + "/findings",
                headers=headers("READER"),
            ).json()
            assert finding["embedding"] == encoder.revision
            assert finding["model"] == (
                MODEL if model.context else "evidence-policy-v3"
            )
            assert finding["model_tokens"] == model.usage
            if finding["insufficient"]:
                assert finding["review_required"] and finding["abstention_reason"]
                assert (
                    not finding["claims"]
                    and not finding["citations"]
                    and not finding["probable_causes"]
                )
            assert sorted(finding["citations"]) == sorted(
                {x["citation"] for x in finding["claims"]}
            )
        except ProviderError as exc:
            finding = {"error": str(exc)}
        elapsed = time.monotonic() - start
        attempts = []
        context = model.context
        for raw in model.responses:
            try:
                answer = Decision.model_validate_json(raw)
                resolve(answer, context)
                attempts.append(
                    dict(output=answer.model_dump(), schema=True, citations_valid=True)
                )
            except ProviderError as exc:
                attempts.append(
                    dict(
                        output=answer.model_dump(),
                        schema=True,
                        citations_valid=False,
                        error=str(exc),
                    )
                )
            except ValueError:
                attempts.append(dict(schema=False, raw=raw))
        refs = []
        for alias, key in (context.aliases() if context else {}).items():
            res = client.get("/v1/evidence/" + str(key), headers=headers("READER"))
            assert (
                res.status_code == 200 and res.json()["body"] == context.evidence[key]
            )
            refs.append(dict(alias=alias, **res.json()))
        expected = [guide, log] if label in ("development", "answerable") else []
        passed = (
            "error" not in finding
            and finding["insufficient"] == (not expected)
            and sorted(x["quote"] for x in finding["claims"]) == sorted(expected)
        )
        records.append(
            dict(
                incident=event,
                split=split,
                inputs=inputs,
                context=context.prompt_data() if context else {},
                label=label,
                internal_match=passed,
                inference_seconds=model.latency,
                references=refs,
                attempts=attempts,
                finding=finding,
                seconds=round(elapsed, 3),
                tokens=model.usage,
                manual_support=None,
            )
        )
        print(
            case, elapsed, model.usage, len(attempts), finding.get("error", "published")
        )
    proc = Path("/proc") / os.environ["SERVER_PID"]
    memory = next(
        x for x in (proc / "status").read_text().splitlines() if x.startswith("VmHWM")
    )
    cpu = sum(map(int, (proc / "stat").read_text().split()[13:15])) / os.sysconf(
        "SC_CLK_TCK"
    )
    report = dict(
        model=MODEL,
        regression_sha256=digest,
        split_sha256=held_digest,
        scores={
            split: metrics([c for c in records if c["split"] == split])
            for split in ("regression", "frozen")
        },
        embedding=encoder.revision,
        runtime="b13571",
        peak_rss=memory,
        cpu_seconds=cpu,
        cases=records,
    )
    Path("artifacts").mkdir(exist_ok=True)
    Path("artifacts/qwen.json").write_text(json.dumps(report, indent=2))
    Path("artifacts/worksheet.md").write_text(worksheet(report), encoding="utf-8")
    for record in records:
        print("CASE_JSON", json.dumps(record))
    print("METRICS", json.dumps({k: v for k, v in report.items() if k != "cases"}))


if __name__ == "__main__":
    main()
