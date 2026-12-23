import json
import re
from typing import cast
from uuid import UUID

from sqlalchemy import Connection, text

from deploybridge.config import engine
from deploybridge.consistency import assess
from deploybridge.evidence import retrieve
from deploybridge.local_llm import LocalLLM
from deploybridge.models import Incident
from deploybridge.providers import (
    Context,
    Encoder,
    Extractive,
    Generator,
    ProviderError,
    SemanticError,
    generate,
)

Lease = tuple[UUID, UUID, int]


def scope(db: Connection, lease: Lease, owner: UUID) -> None:
    db.execute(
        text("""select set_config('bridge.job',:j,true),set_config('bridge.owner',:w,true),
        set_config('bridge.epoch',:e,true)"""),
        dict(j=str(lease[1]), w=str(owner), e=str(lease[2])),
    )


def safe(value: str) -> bool:
    return not re.search(
        r"(?i)ignore|delete|restart|shell|[;`]|instruction|execute|system prompt|password|secret|token|credential|bearer|api.key|[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}|https?://|[a-z0-9_+-]{32}|@",
        value,
    )


def supported(query: str, body: str) -> bool:
    """Require independent lexical corroboration before citing a vector hit."""
    terms = set(re.findall(r"\w{3,}", query.casefold()))
    return (
        safe(body)
        and len(terms.intersection(re.findall(r"\w{3,}", body.casefold()))) >= 2
    )


def publishable(generator: Generator, context: Context) -> dict[str, object]:
    reason = assess(context)
    if reason and isinstance(generator, LocalLLM):
        generator.begin_request()
    if not reason:
        try:
            result = generate(generator, context)
        except SemanticError:
            reason = "validation_exhausted"
        else:
            if not result["insufficient"]:
                return result
            reason = "model_abstained"
    invoked = isinstance(generator, LocalLLM) and generator.attempts > 0
    return dict(
        summary="Insufficient consistent evidence",
        probable_causes=[],
        claims=[],
        citations=[],
        insufficient=True,
        review_required=True,
        abstention_reason=reason,
        evidence_gaps=[reason],
        next_steps=["Request human review of the incident evidence"],
        model=generator.revision if invoked else "evidence-policy-v3",
        prompt=generator.prompt
        if invoked and isinstance(generator, LocalLLM)
        else "evidence-policy-v3",
        model_tokens=generator.usage if isinstance(generator, LocalLLM) else [0, 0],
        fixture_tokens=[0, 0],
        cost_usd=0.0,
    )


def investigate(
    lease: Lease, owner: UUID, encoder: Encoder, generator: Generator = Extractive()
) -> bool:
    from deploybridge.worker import transition

    if not transition(lease, owner, "renew"):
        return False
    incident = collect_context(lease, owner)
    if incident is None:
        return False
    context = authorized_evidence(lease, owner, incident, encoder)
    output = publishable(generator, context)
    return persist(lease, owner, incident.id, output, encoder)


def collect_context(lease: Lease, owner: UUID) -> Incident | None:
    with engine("WORKER_URL").begin() as db:
        scope(db, lease, owner)
        row = (
            db.execute(text("select id,tenant,payload,created from bridge.context()"))
            .mappings()
            .first()
        )
        if not row or lease[0] != row.tenant:
            return None
        return Incident.model_validate(
            dict(id=row.id, payload=row.payload, created=row.created)
        )


def authorized_evidence(
    lease: Lease, owner: UUID, incident: Incident, encoder: Encoder
) -> Context:
    with engine("WORKER_URL").begin() as db:
        scope(db, lease, owner)
        # Read the authoritative stored payload, preserving the Phase 2 prompt's
        # UTC representation rather than reserializing a parsed datetime.
        row = db.execute(text("select tenant,id,payload from bridge.context()")).first()
        if not row or row.tenant != lease[0] or row.id != incident.id:
            raise ProviderError("lost_lease")
        payload = row.payload
        service = payload["service"]
        query = payload["description"][:400]
        groups = []
        if safe(query) and safe(service):
            for kind in ("runbook", "log"):
                rows = retrieve(db, service, query, kind, "hybrid", encoder, 3)
                groups.append([p for p in rows if supported(query, p.body)])
    passages = (
        {p.id: p.body for group in groups for p in group}
        if groups and all(groups)
        else {}
    )
    context = Context(
        service=service if safe(service) else "redacted",
        description=query if safe(query) else "redacted",
        severity=payload["severity"],
        occurred_at=payload["occurred_at"],
        evidence=passages,
        logs=frozenset(p.id for p in groups[-1]) if passages else frozenset(),
    )
    return context


def persist(
    lease: Lease,
    owner: UUID,
    incident_id: UUID,
    output: dict[str, object],
    encoder: Encoder,
    checkpoint: str | None = None,
    phase: str | None = None,
    body: str | None = None,
) -> bool:
    cited = [UUID(x) for x in cast(list[str], output["citations"])]
    output["embedding"] = encoder.revision
    with engine("WORKER_URL").begin() as db:
        scope(db, lease, owner)
        args = dict(
            t=lease[0],
            j=lease[1],
            w=owner,
            e=lease[2],
            i=incident_id,
            data=json.dumps(output),
        )
        if not db.scalar(text("select bridge.transition(:t,:j,:w,:e,'renew')"), args):
            return False
        for chunk in cited:
            if not db.scalar(
                text("select 1 from bridge.chunks where id=:c"), {"c": chunk}
            ):
                raise ProviderError("evidence_revoked")
        db.execute(
            text("insert into bridge.findings values(:t,:i,cast(:data as jsonb))"), args
        )
        for chunk in cited:
            db.execute(
                text("insert into bridge.citations values(:t,:i,:c)"),
                {**args, "c": chunk},
            )
        if checkpoint is not None:
            db.execute(
                text("select a1.start_flow(:t,:i,:phase,cast(:snap as jsonb),:body)"),
                {**args, "phase": phase, "snap": checkpoint, "body": body},
            )
        if not db.scalar(
            text("select bridge.transition(:t,:j,:w,:e,'complete')"), args
        ):
            raise ProviderError("lost_lease")
    return True
