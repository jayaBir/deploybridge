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
        "Reviewer ______   Date ______   Independent decision ______",
        "For each proposed claim mark supported, unsupported or uncertain. Check source relevance, conflicting evidence and whether abstention was warranted. Blank judgments are intentional. Development is excluded from scoring.",
    ]
    for case in report["cases"]:
        event = case["incident"]
        split = "development" if case["label"] == "development" else "frozen"
        rows.append(f"## {event['service']} ({split})")
        rows.append(
            f"{event['description']} / {event['severity']} / {event['occurred_at']}"
        )
        for ref in case["references"]:
            rows.append(
                f"- {ref['alias']} / {ref['name']} v{ref['version']} [{ref['start_pos']},{ref['end_pos']}) / {ref['id']} / {ref['body']}"
            )
        if not case["references"]:
            rows.append("No eligible evidence pair. No model call.")
            for doc in case["inputs"]:
                rows.append(f"Excluded input ({doc['kind']}) / {doc['content']}")
        for i, attempt in enumerate(case["attempts"], 1):
            outcome = attempt.get(
                "error", "validated" if attempt["schema"] else "invalid schema"
            )
            rows.append(f"**Attempt {i} / {outcome}**")
            if not attempt["schema"]:
                rows.append(json.dumps(attempt["raw"]))
                continue
            decision = attempt["output"]
            for item in decision["claims"]:
                rows.append(f"- {item['alias']} / {item['quote']} / judgment ______")
            if not decision["claims"]:
                rows.append("Model abstained.")
            rows.append("Proposed check / " + decision["next_step"])
        finding = case["finding"]
        result = finding.get(
            "error",
            "published abstention"
            if finding.get("insufficient")
            else "published claims",
        )
        rows.append(
            f"Result / {result}. Citation verdict ______  Abstention verdict ______  Notes ______"
        )
    return "\n\n".join(rows) + "\n"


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
    ]:
        when = "2026-01-10T10:00:00Z"
        inputs = []
        if guide:
            for kind, body in [("runbook", guide), ("log", log)]:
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
            assert finding["model"] == (MODEL if model.context else "no-evidence-v2")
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
        split_sha256=digest,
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
