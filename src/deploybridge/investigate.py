import json
import re
from uuid import UUID

from sqlalchemy import Connection, text

from deploybridge.config import engine
from deploybridge.evidence import retrieve
from deploybridge.providers import (
    Context,
    Encoder,
    Extractive,
    Generator,
    ProviderError,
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
        r"(?i)ignore|instruction|execute|system prompt|password|secret|token|credential|bearer|api.key|https?://|[a-z0-9_+-]{32}|@",
        value,
    )


def supported(query: str, body: str) -> bool:
    """Require independent lexical corroboration before citing a vector hit."""
    terms = set(re.findall(r"\w{3,}", query.casefold()))
    return (
        safe(body)
        and len(terms.intersection(re.findall(r"\w{3,}", body.casefold()))) >= 2
    )


def investigate(
    lease: Lease, owner: UUID, encoder: Encoder, generator: Generator = Extractive()
) -> bool:
    from deploybridge.worker import transition

    if not transition(lease, owner, "renew"):
        return False
    with engine("WORKER_URL").begin() as db:
        scope(db, lease, owner)
        incident = db.execute(
            text("select id,tenant,payload from bridge.context()")
        ).first()
        if not incident or lease[0] != incident.tenant:
            return False
        service = incident.payload["service"]
        query = incident.payload["description"][:400]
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
    output = generate(
        generator,
        Context(service=service if safe(service) else "redacted", evidence=passages),
    )
    output["embedding"] = encoder.revision
    with engine("WORKER_URL").begin() as db:
        scope(db, lease, owner)
        args = dict(
            t=lease[0],
            j=lease[1],
            w=owner,
            e=lease[2],
            i=incident.id,
            data=json.dumps(output),
        )
        if not db.scalar(text("select bridge.transition(:t,:j,:w,:e,'renew')"), args):
            return False
        for chunk in passages:
            if not db.scalar(
                text("select 1 from bridge.chunks where id=:c"), {"c": chunk}
            ):
                raise ProviderError("evidence_revoked")
        db.execute(
            text("insert into bridge.findings values(:t,:i,cast(:data as jsonb))"), args
        )
        for chunk in passages:
            db.execute(
                text("insert into bridge.citations values(:t,:i,:c)"),
                {**args, "c": chunk},
            )
        if not db.scalar(
            text("select bridge.transition(:t,:j,:w,:e,'complete')"), args
        ):
            raise ProviderError("lost_lease")
    return True
