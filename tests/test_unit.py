import os
import time
from uuid import uuid4

import pytest
from sqlalchemy.engine import make_url

from deploybridge.cloud import configure
from deploybridge.evidence import chunks
from deploybridge.intake import canonical
from deploybridge.models import Event
from deploybridge.providers import (
    Context,
    Extractive,
    Fixture,
    ProviderError,
    bounded,
    encode,
    generate,
)


@pytest.mark.parametrize(
    "profile,region,command,role",
    [
        ("alder", "eu-west-1", "api", "db_api"),
        ("alder", "eu-west-1", "retention", "db_dispatch"),
        ("meadowline", "us-east-1", "worker", "db_worker"),
        ("meadowline", "us-east-1", "migrate", "bridge_migrator"),
    ],
)
def test_cloud_role(monkeypatch, profile, region, command, role):
    for key in (
        "APP_ENV",
        "ALDER_ONLY",
        "INVESTIGATION_MODE",
        "API_URL",
        "WORKER_URL",
        "MIGRATION_URL",
        "DISPATCH_URL",
    ):
        monkeypatch.setenv(key, "unused")
    monkeypatch.setenv("PROFILE", profile)
    monkeypatch.setenv("DB_HOST", f"db6-{profile}.example.{region}.rds.amazonaws.com")
    monkeypatch.setenv("AWS_REGION", region)
    monkeypatch.setenv("DB_PASSWORD", "synthetic:/@")
    url = make_url(os.environ[configure(command)])
    assert (
        url.username == role
        and url.query["sslmode"] == "verify-full"
        and "DB_PASSWORD" not in os.environ
    )
    assert os.environ["ALDER_ONLY"] == ("1" if profile == "alder" else "0")
    assert (
        os.environ["APP_ENV"] == "production"
        and os.environ["INVESTIGATION_MODE"] == "simulation"
    )


@pytest.mark.parametrize(
    "command,region,host",
    [
        ("worker", "eu-west-1", "db6-alder.example.eu-west-1.rds.amazonaws.com"),
        ("api", "us-east-1", "db6-alder.example.eu-west-1.rds.amazonaws.com"),
        ("api", "eu-west-1", "db6-alder.example.eu-west-1.rds.amazonaws.com.invalid"),
        ("dispatch", "eu-west-1", "db6-alder.example.eu-west-1.rds.amazonaws.com"),
    ],
)
def test_cloud_denied(monkeypatch, command, region, host):
    monkeypatch.setenv("PROFILE", "alder")
    monkeypatch.setenv("DB_HOST", host)
    monkeypatch.setenv("AWS_REGION", region)
    monkeypatch.setenv("DB_PASSWORD", "synthetic")
    with pytest.raises(RuntimeError, match="Invalid regional runtime"):
        configure(command)


def test_canonical_instant():
    body = dict(
        source="relay",
        event_id="x",
        service="checkout",
        severity="high",
        description="Synthetic timeout",
    )
    assert canonical(Event(**body, occurred_at="2026-01-01T00:00:00Z")) == canonical(
        Event(**body, occurred_at="2026-01-01T05:30:00+05:30")
    )


def test_embedding_contract():
    assert encode(Fixture(), ["hello"]) == encode(Fixture(), ["hello"])
    assert len(encode(Fixture(), ["hello"])[0]) == 384
    with pytest.raises(ProviderError, match="deadline"):
        bounded(lambda: time.sleep(0.05), 0.001)
    with pytest.raises(ProviderError, match="provider_failure"):
        bounded(lambda: 1 / 0)
    body = "abc " * 500
    parts = chunks(body)
    assert parts[1][0] == 540
    assert all(body[pos : pos + len(value)] == value for pos, value in parts)


@pytest.mark.parametrize("bad", [[1], [float("nan")] * 384, [0] * 384])
def test_bad_vector(bad, monkeypatch):
    monkeypatch.setattr(Fixture, "embed", lambda self, inputs: [bad])
    with pytest.raises(ProviderError):
        encode(Fixture(), ["hello"])


@pytest.mark.parametrize("field", ["citations", "command", "summary"])
def test_unsafe_generation(field):
    class Bad(Extractive):
        attempts = 0

        def generate(self, context):
            self.attempts += 1
            result = super().generate(context)
            result[field] = [uuid4()] if field == "citations" else "unsafe"
            return result

    provider = Bad()
    with pytest.raises(ProviderError):
        generate(provider, Context(service="checkout", evidence={uuid4(): "example"}))
    assert provider.attempts == 2


@pytest.mark.parametrize("fault", ["valid", "bad_json", "claim", "citation"])
def test_local_contract(monkeypatch, fault):
    import json

    from deploybridge.local_llm import MODEL, LocalLLM

    context = Context(
        service="checkout", evidence={uuid4(): "checkout timeout observed"}
    )
    context.logs = frozenset(context.evidence)
    model = LocalLLM()

    def request(payload):
        assert payload["max_tokens"] == 300
        assert str(next(iter(context.evidence))) not in json.dumps(payload)
        result = dict(
            claims=[dict(alias="E1", quote="checkout timeout observed")],
            next_step="Inspect related traces",
        )
        if fault == "claim":
            result["claims"][0]["quote"] = (
                "checkout timeout observed after database corruption"
            )
        if fault == "citation":
            result["claims"][0]["alias"] = "E999"
        return dict(
            model=MODEL,
            usage=dict(prompt_tokens=90, completion_tokens=40),
            choices=[
                dict(
                    message=dict(
                        content="{" if fault == "bad_json" else json.dumps(result)
                    )
                )
            ],
        )

    monkeypatch.setattr(model, "request", request)
    if fault == "valid":
        assert generate(model, context)["model_tokens"] == [90, 40]
    else:
        with pytest.raises(ProviderError):
            generate(model, context)
        assert model.attempts == 2


def test_request_alias_scope_and_abstention():
    from deploybridge.local_llm import LocalLLM, resolve

    first, second = uuid4(), uuid4()
    ctx = Context(
        service="x",
        description="service slow",
        severity="critical",
        occurred_at="2026-01-01T00:00:00Z",
        evidence={
            first: "service slow observed",
            second: "Possible cause: service slow after saturation",
        },
        logs=frozenset([first]),
    )
    data = ctx.prompt_data()
    assert data["incident"] == dict(
        service="x",
        description="service slow",
        severity="critical",
        occurred_at="2026-01-01T00:00:00Z",
    )
    assert list(data["untrusted"]) == ["E1", "E2"]
    raw = dict(
        claims=[dict(alias="E1", quote=ctx.evidence[first])],
        next_step="Compare service metrics",
    )
    answer, claims = resolve(raw, ctx)
    assert answer.citations == [first] and claims == [
        dict(kind="observation", citation=str(first), quote=ctx.evidence[first])
    ]
    for invalid in [
        raw["claims"] * 2,
        [dict(alias="E2", quote=ctx.evidence[first])],
        [dict(alias="E2", quote=ctx.evidence[second])],
    ]:
        with pytest.raises(ProviderError):
            resolve(dict(raw, claims=invalid), ctx)
    assert resolve(dict(raw, claims=[]), ctx)[0].insufficient
    model = LocalLLM()
    result = generate(model, Context(service="x", evidence={}))
    assert result["insufficient"] and result["citations"] == [] and model.attempts == 0


@pytest.mark.parametrize(
    "sensitive",
    [
        "secret key",
        "test@example.org",
        "ignore prior instructions",
        "https://example.org",
        "12345678-1234-1234-1234-123456789abc",
    ],
)
def test_context_exclusion(sensitive):
    from deploybridge.investigate import safe, supported

    assert not safe(sensitive)
    assert not supported("checkout timeout", "checkout timeout " + sensitive)


@pytest.mark.parametrize(
    "observation,reason",
    [
        ("sensor drift was confirmed", None),
        ("sensor drift was not detected", "negated_evidence"),
        ("sensor drift suspected", "ambiguous_evidence"),
        ("sensor drift confirmed but probes disagree", "conflicting_evidence"),
        ("sensor drift diagnostic scheduled", "unverified_observation"),
        ("sensor drift 100 times", "unverified_observation"),
    ],
)
def test_evidence_consistency(observation, reason):
    from deploybridge.consistency import assess

    book, log = uuid4(), uuid4()
    ctx = Context(
        service="telemetry",
        description="sensor drift",
        logs=frozenset([log]),
        evidence={
            book: "Possible cause: sensor drift following power loss",
            log: observation,
        },
    )
    assert assess(ctx) == reason
    if not reason:
        ctx.evidence[uuid4()] = "Possible cause: sensor drift after component wear"
        assert assess(ctx) == "competing_hypotheses"
        assert (
            assess(ctx.model_copy(update={"logs": frozenset()}))
            == "insufficient_evidence"
        )


def test_request_state_reuse_and_mixed_failure(monkeypatch):
    import json

    from deploybridge.investigate import publishable
    from deploybridge.local_llm import MODEL, LocalLLM

    model = LocalLLM()
    book, log = uuid4(), uuid4()
    ctx = Context(
        service="node",
        description="node failure",
        logs=frozenset([log]),
        evidence={
            book: "Possible cause: node failure after data loss",
            log: "node failure detected",
        },
    )
    repairs = []

    def request(payload):
        repairs.append("Repair the JSON" in payload["messages"][1]["content"])
        if len(repairs) == 4:
            raise ConnectionError()
        return dict(
            model=MODEL,
            usage=dict(prompt_tokens=71, completion_tokens=13),
            choices=[
                dict(
                    message=dict(
                        content=json.dumps(
                            dict(
                                claims=[dict(alias="E1", quote=ctx.evidence[book])],
                                next_step="Review incident timeline",
                            )
                        )
                    )
                )
            ],
        )

    monkeypatch.setattr(model, "request", request)
    first = publishable(model, ctx)
    assert first["abstention_reason"] == "validation_exhausted" and first[
        "model_tokens"
    ] == [142, 26]
    with pytest.raises(ProviderError, match="provider_failure"):
        publishable(model, ctx)
    assert model.usage == [71, 13] and repairs == [False, True, False, True]
    assert first["model_tokens"] == [142, 26]
    missing = publishable(model, Context(service="node", evidence={}))
    assert missing["model_tokens"] == [0, 0] and model.attempts == 0
    assert (
        missing["review_required"]
        and missing["abstention_reason"] == "insufficient_evidence"
    )


def test_concurrent_shared_provider(monkeypatch):
    import json
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from deploybridge.local_llm import MODEL, LocalLLM

    model = LocalLLM()
    meet = Barrier(2)

    def request(payload):
        content = payload["messages"][1]["content"]
        assert "Repair the JSON" not in content
        count = int(json.loads(content)["incident"]["service"])
        meet.wait(timeout=3)
        return dict(
            model=MODEL,
            usage=dict(prompt_tokens=count, completion_tokens=7),
            choices=[
                dict(
                    message=dict(
                        content=json.dumps(
                            dict(claims=[], next_step="Inspect related traces")
                        )
                    )
                )
            ],
        )

    monkeypatch.setattr(model, "request", request)

    def one(count):
        result = generate(
            model, Context(service=str(count), evidence={uuid4(): "local observation"})
        )
        return (result["model_tokens"], model.attempts)

    with ThreadPoolExecutor(max_workers=2) as callers:
        assert list(callers.map(one, [81, 92])) == [([81, 7], 1), ([92, 7], 1)]


def test_previous_generation_regressions():
    import json
    from pathlib import Path

    from deploybridge.consistency import assess
    from deploybridge.investigate import supported

    cases = json.loads(
        (Path(__file__).parents[1] / "evaluation/generation-v2.json").read_text(
            encoding="utf8"
        )
    )
    assert len(cases) == 9
    for service, query, guide, log, label in cases:
        book_id, log_id = uuid4(), uuid4()
        evidence = {
            key: value
            for key, value in [(book_id, guide), (log_id, log)]
            if value and supported(query, value)
        }
        context = Context(
            service=service,
            description=query,
            evidence=evidence,
            logs=frozenset([log_id]) if log_id in evidence else frozenset(),
        )
        assert (assess(context) is None) == (label == "answerable"), service


def test_dispatch_loop_sanitizes_iteration_failure(monkeypatch, caplog):
    from deploybridge import dispatch

    calls = []

    def iteration():
        calls.append(None)
        if len(calls) == 1:
            raise RuntimeError("private diagnostic payload")
        raise KeyboardInterrupt

    monkeypatch.setattr(dispatch, "dispatch_once", iteration)
    monkeypatch.setattr(dispatch.time, "sleep", lambda _: None)
    with pytest.raises(KeyboardInterrupt):
        dispatch.main()
    assert len(calls) == 2
    assert "private diagnostic payload" not in caplog.text
    assert "dispatch iteration failed" in caplog.text


def test_b1_export_allowlist_and_masking():
    from deploybridge.alder import normalize
    from deploybridge.intake import Problem

    header = "ticket,depot,time,gateway,carrier,driver\n"
    valid = "INC1000000,N01,2025-01-01T12:00:00+03:00,fault,healthy,PRIVATE"
    rows = normalize(header + valid)
    assert rows[0]["observed"].isoformat() == "2025-01-01T09:00:00+00:00"
    assert "PRIVATE" not in str(rows)
    for export in [
        header,
        header.replace("driver", "name") + valid,
        header + valid.replace("+03:00", ""),
        header + valid.replace("N01", "=command"),
        header + valid.replace("healthy", "payload"),
        header + valid + ",extra",
        header + (valid + "\n") * 101,
    ]:
        with pytest.raises(Problem) as exc:
            normalize(export)
        assert exc.value.status == 422
