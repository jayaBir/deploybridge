import time
from uuid import uuid4

import pytest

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
    model = LocalLLM()

    def request(payload):
        assert payload["max_tokens"] == 300
        result = dict(
            summary="checkout timeout observed",
            probable_causes=[],
            citations=[str(next(iter(context.evidence)))],
            insufficient=False,
            evidence_gaps=[],
            next_steps=["Verify trace"],
        )
        if fault == "claim":
            result["probable_causes"] = ["Database corruption"]
        if fault == "citation":
            result["citations"] = [str(uuid4())]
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
