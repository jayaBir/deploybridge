import hashlib
import json
import os
import re
from typing import Literal
from uuid import UUID, uuid5

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text

from deploybridge.intake import Problem
from deploybridge.providers import Encoder, encode

Mode = Literal["lexical", "semantic", "hybrid"]


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}\.(md|txt)$")
    service: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    kind: Literal["runbook", "log"] = "runbook"
    acl: Literal["manager", "tenant"] = "tenant"
    observed_at: AwareDatetime | None = None
    linked_incident: UUID | None = None
    content: str = Field(min_length=1, max_length=32768)


class Receipt(BaseModel):
    status: Literal["published", "superseded"] = "published"
    document: UUID
    version: int
    ingestion: UUID
    digest: str
    model: str


class Passage(BaseModel):
    id: UUID
    document: UUID
    version: int
    name: str
    kind: str
    start_pos: int
    body: str
    end_pos: int


def chunks(body: str, size: int = 600, overlap: int = 60) -> list[tuple[int, str]]:
    if not 0 <= overlap < size or not 64 <= size <= 1000:
        raise ValueError("chunk bounds")
    parts = []
    start = 0
    while start < len(body):
        end = min(start + size, len(body))
        boundary = body.rfind("\n", start + size // 2, end)
        if end < len(body) and boundary > start + overlap:
            end = boundary
        if body[start:end].strip():
            parts.append((start, body[start:end]))
        if end == len(body):
            break
        start = end - overlap
    return parts


def publish(db: Connection, tenant: UUID, item: Upload, provider: Encoder) -> Receipt:
    if (item.kind == "log") != (item.observed_at is not None) or (
        item.kind == "runbook" and item.linked_incident
    ):
        raise Problem(422, "invalid_event_time")
    if item.linked_incident and not db.scalar(
        text(
            "select 1 from bridge.incidents where id=:id and payload->>'service'=:service"
        ),
        dict(id=item.linked_incident, service=item.service),
    ):
        raise Problem(422, "invalid_association")
    body = item.content.replace("\r\n", "\n").replace("\r", "\n")
    if (
        not body.strip()
        or len(body.encode()) > 32768
        or re.search(r"[\x00-\x08\x0b-\x1f]", body)
    ):
        raise Problem(422, "invalid_text")
    params = item.model_dump(exclude={"content"})
    params.update(
        t=tenant,
        digest=hashlib.sha256(body.encode()).hexdigest(),
        model=provider.revision,
    )
    db.execute(
        text("""insert into bridge.documents(tenant,name,service,kind,acl)
        values(:t,:name,:service,:kind,:acl) on conflict do nothing"""),
        params,
    )
    doc = db.execute(
        text("""select id,current_version,acl from bridge.documents
        where tenant=:t and service=:service and kind=:kind and name=:name for update"""),
        params,
    ).one()
    params.update(d=doc.id, v=(doc.current_version or 0) + 1)
    if not doc.current_version:
        params["v"] = db.scalar(
            text(
                "select coalesce(max(version),0)+1 from bridge.revisions where tenant=:t and document=:d"
            ),
            params,
        )
    if doc.acl == item.acl:
        old = (
            db.execute(
                text("""select * from bridge.revisions where tenant=:t and document=:d
            and version=:v-1 and digest=:digest and model=:model and observed_at is not distinct from :observed_at and linked_incident is not distinct from :linked_incident"""),
                params,
            )
            .mappings()
            .first()
        )
        if old and doc.current_version:
            return Receipt.model_validate(old)
    parts = chunks(
        body, int(os.getenv("CHUNK_SIZE", "600")), int(os.getenv("CHUNK_OVERLAP", "60"))
    )
    vectors = encode(provider, [part for _, part in parts])
    row = (
        db.execute(
            text("""insert into bridge.revisions(tenant,document,version,digest,model,observed_at,linked_incident)
        values(:t,:d,:v,:digest,:model,:observed_at,:linked_incident) returning *"""),
            params,
        )
        .mappings()
        .one()
    )
    db.execute(
        text("""insert into bridge.chunks(tenant,id,document,version,start_pos,body,embedding)
        values(:t,:id,:d,:v,:pos,:body,cast(:vec as vector))"""),
        [
            {
                **params,
                "id": uuid5(doc.id, f"{params['v']}/{pos}"),
                "pos": pos,
                "body": part,
                "vec": json.dumps(vec),
            }
            for (pos, part), vec in zip(parts, vectors, strict=True)
        ],
    )
    db.execute(
        text(
            "update bridge.documents set current_version=:v,acl=:acl where tenant=:t and id=:d"
        ),
        params,
    )
    return Receipt.model_validate(row)


PASSAGES = """select c.id,c.document,c.version,d.name,d.kind,c.start_pos,c.body,
 c.start_pos+length(c.body) as end_pos from bridge.chunks c
 join bridge.documents d on d.tenant=c.tenant and d.id=c.document and d.current_version=c.version
 join bridge.revisions r on r.tenant=c.tenant and r.document=c.document and r.version=c.version """


def retrieve(
    db: Connection,
    service: str,
    query: str,
    kind: str,
    mode: Mode,
    provider: Encoder,
    k: int = 5,
    threshold: float = 0.25,
) -> list[Passage]:
    if not 1 <= k <= 20 or mode not in ("lexical", "semantic", "hybrid"):
        raise ValueError("search bounds")
    args = dict(
        service=service,
        q=query,
        kind=kind,
        k=k * 3,
        model=provider.revision,
        threshold=threshold,
    )
    filters = """ where d.service=:service and d.kind=:kind and d.acl='tenant' and r.model=:model """
    if kind == "log":
        filters += """ and exists(select from bridge.context() i where i.tenant=r.tenant and
            (r.linked_incident=i.id or (r.linked_incident is null and
            abs(extract(epoch from r.observed_at-(i.payload->>'occurred_at')::timestamptz))<=:window))) """
        args["window"] = int(os.getenv("LOG_WINDOW_SECONDS", "1800"))
    branches = []
    if mode != "semantic":
        branches.append(""" and c.search @@ websearch_to_tsquery('english',:q)
            order by ts_rank_cd(c.search,websearch_to_tsquery('english',:q)) desc,c.id limit :k""")
    if mode != "lexical":
        args["vec"] = json.dumps(encode(provider, [query])[0])
        branches.append(""" and 1-(c.embedding <=> cast(:vec as vector))>=:threshold
            order by c.embedding <=> cast(:vec as vector),c.id limit :k""")
    results: dict[UUID, Passage] = {}
    scores: dict[UUID, float] = {}
    for branch in branches:
        for rank, row in enumerate(
            db.execute(text(PASSAGES + filters + branch), args).mappings(), 1
        ):
            passage = Passage.model_validate(row)
            results[passage.id] = passage
            scores[passage.id] = scores.get(passage.id, 0) + 1 / (60 + rank)
    return [
        results[key] for key in sorted(scores, key=lambda key: (-scores[key], key))[:k]
    ]
