import hashlib
import logging
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from functools import lru_cache
from pathlib import Path
from typing import Callable, Protocol, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

T = TypeVar("T")
pool = ThreadPoolExecutor(max_workers=2)


class ProviderError(Exception):
    pass


class SemanticError(ProviderError):
    """A model response was received but failed content validation."""


def bounded(call: Callable[[], T], seconds: float = 5) -> T:
    deadline = time.monotonic() + seconds
    errors: list[Exception] = []
    for _ in range(2):
        future = pool.submit(call)
        try:
            return future.result(timeout=max(0, deadline - time.monotonic()))
        except TimeoutError:
            future.cancel()
            raise ProviderError("deadline") from None
        except Exception as exc:
            errors.append(exc)
    if all(isinstance(error, SemanticError) for error in errors):
        raise SemanticError("validation_exhausted")
    raise ProviderError("provider_failure") from next(
        error for error in errors if not isinstance(error, SemanticError)
    )


class Encoder(Protocol):
    revision: str

    def embed(self, inputs: list[str]) -> list[list[float]]: ...


class Fixture:
    revision = "hash-384-v1"

    def embed(self, inputs: list[str]) -> list[list[float]]:
        rows = []
        for value in inputs:
            vector = [0.0] * 384
            for term in re.findall(r"\w+", value.lower()):
                vector[int(hashlib.sha256(term.encode()).hexdigest(), 16) % 384] += 1
            rows.append(vector)
        return rows


class MiniLM:
    revision = "MiniLM-L6-v2@1110a243fdf4706b3f48f1d95db1a4f5529b4d41/quint8"

    def __init__(self, folder: Path) -> None:
        from importlib import import_module

        for digest, name in {
            "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037": "tokenizer.json",
            "b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21": "model_quint8_avx2.onnx",
        }.items():
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
                raise ProviderError("model_digest")
        ort = import_module("onnxruntime")
        Tokenizer = import_module("tokenizers").Tokenizer
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_padding()
        self.tokenizer.enable_truncation(max_length=256)
        self.model = ort.InferenceSession(
            str(folder / "model_quint8_avx2.onnx"), providers=["CPUExecutionProvider"]
        )

    def embed(self, inputs: list[str]) -> list[list[float]]:
        from importlib import import_module

        np = import_module("numpy")
        encoded = self.tokenizer.encode_batch(inputs)
        ids = np.asarray([x.ids for x in encoded], dtype=np.int64)
        mask = np.asarray([x.attention_mask for x in encoded], dtype=np.int64)
        vectors = np.asarray(
            self.model.run(
                None,
                {
                    "input_ids": ids,
                    "attention_mask": mask,
                    "token_type_ids": np.zeros_like(ids),
                },
            )[0]
        )
        return [
            list(map(float, row))
            for row in (vectors * mask[:, :, None]).sum(axis=1)
            / mask.sum(axis=1)[:, None]
        ]


def encode(provider: Encoder, inputs: list[str]) -> list[list[float]]:
    start = time.monotonic()
    rows = []
    for index in range(0, len(inputs), 16):
        batch = inputs[index : index + 16]
        values = bounded(lambda: provider.embed(batch))
        if len(values) != len(batch):
            raise ProviderError("batch")
        for row in values:
            if len(row) != 384 or any(type(x) not in (int, float) for x in row):
                raise ProviderError("dimension")
            norm = math.hypot(*row)
            if not math.isfinite(norm) or norm == 0:
                raise ProviderError("vector")
            rows.append([x / norm for x in row])
    logging.getLogger("deploybridge.embedding").info(
        "model=%s inputs=%d elapsed_ms=%.2f",
        provider.revision,
        len(inputs),
        1000 * (time.monotonic() - start),
    )
    return rows


class Context(BaseModel):
    service: str
    description: str = ""
    severity: str = ""
    occurred_at: str = ""
    evidence: dict[UUID, str]
    logs: frozenset[UUID] = frozenset()

    def aliases(self) -> dict[str, UUID]:
        return {f"E{i}": key for i, key in enumerate(self.evidence, 1)}

    def kind(self, key: UUID) -> str:
        return "observation" if key in self.logs else "hypothesis"

    def prompt_data(self) -> dict[str, object]:
        return dict(
            incident=dict(
                service=self.service,
                description=self.description,
                severity=self.severity,
                occurred_at=self.occurred_at,
            ),
            untrusted={
                alias: dict(kind=self.kind(key), quote=self.evidence[key])
                for alias, key in self.aliases().items()
            },
        )


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str
    probable_causes: list[str]
    evidence_gaps: list[str]
    next_steps: list[str]
    citations: list[UUID]
    insufficient: bool


class Generator(Protocol):
    revision: str

    def generate(self, context: Context) -> object: ...
    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float: ...


class Extractive:
    revision = "fixture-extract-v1"

    def estimate_cost(self, input_tokens: int, output_tokens: int) -> float:
        return 0.0

    def generate(self, context: Context) -> object:
        return Answer(
            summary=f"{context.service} incident under review",
            probable_causes=[
                x
                for x in context.evidence.values()
                if x.lower().startswith("possible cause:")
            ],
            evidence_gaps=[]
            if context.evidence
            else ["Missing matching log or runbook"],
            next_steps=["Verify the service trace with the duty lead"],
            citations=list(context.evidence),
            insufficient=not context.evidence,
        ).model_dump()


def generate(provider: Generator, context: Context) -> dict[str, object]:
    from deploybridge.local_llm import LocalLLM, resolve

    state = provider.begin_request() if isinstance(provider, LocalLLM) else None
    expected = Extractive().generate(context)
    local = isinstance(provider, LocalLLM)

    if local and not context.evidence:
        return {
            **Answer.model_validate(expected).model_dump(mode="json"),
            "claims": [],
            "model": "no-evidence-v2",
            "fixture_tokens": [0, 0],
            "prompt": "no-evidence-v2",
            "model_tokens": [0, 0],
            "cost_usd": 0.0,
        }
    claims: list[dict[str, str]] = []

    def validated() -> Answer:
        try:
            raw = (
                provider.attempt(context, state)
                if isinstance(provider, LocalLLM) and state is not None
                else provider.generate(context)
            )
            if local:
                answer, resolved = resolve(raw, context)
                claims[:] = resolved
                return answer
            answer = Answer.model_validate(raw)
        except ValidationError:
            if local:
                raise SemanticError("schema") from None
            raise ProviderError("schema") from None
        if set(answer.citations) != set(context.evidence) or len(
            answer.citations
        ) != len(context.evidence):
            raise ProviderError("invalid_citations")
        if answer.model_dump() != expected:
            raise ProviderError("unsupported_output")
        return answer

    answer = bounded(validated, 40 if local else 5)
    counts = [
        len(re.findall(r"\w+|[^\w\s]", s))
        for s in (context.model_dump_json(), answer.model_dump_json())
    ]
    return {
        **answer.model_dump(mode="json"),
        "claims": claims
        if local
        else [
            {
                "citation": str(key),
                "quote": context.evidence[key],
                "kind": context.kind(key),
            }
            for key in answer.citations
        ],
        "model": provider.revision,
        "prompt": provider.prompt if isinstance(provider, LocalLLM) else "extract-v1",
        "model_tokens": provider.usage if isinstance(provider, LocalLLM) else None,
        "fixture_tokens": counts,
        "cost_usd": provider.estimate_cost(*counts),
    }


@lru_cache
def encoder() -> Encoder:
    folder = os.getenv("MINILM_DIR")
    return MiniLM(Path(folder)) if folder else Fixture()
