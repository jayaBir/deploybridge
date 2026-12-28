import hmac
import json
import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Connection, text
from sqlalchemy.exc import SQLAlchemyError

from deploybridge import alder
from deploybridge.config import engine
from deploybridge.evidence import PASSAGES, Passage, Receipt, Upload, publish
from deploybridge.intake import Problem, accept, canonical
from deploybridge.models import Accepted, Event, Incident, Job, Page
from deploybridge.providers import Answer, ProviderError, encoder


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    engine("API_URL")
    yield


app = FastAPI(title="DeployBridge", lifespan=lifespan)


@app.middleware("http")
async def correlate(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    request.state.id = uuid4()
    if os.getenv("ALDER_ONLY") == "1" and not (
        request.url.path
        in {
            "/live",
            "/ready",
            "/dashboard",
            "/v1/config",
            "/v1/config/preview",
            "/v1/b1",
        }
        or request.url.path.startswith("/v1/b1/")
    ):
        return error(request, 404, "not_found")
    response = await call_next(request)
    response.headers["X-Request-ID"] = str(request.state.id)
    logging.getLogger("uvicorn.error").info(
        json.dumps(
            dict(
                event="request",
                request_id=str(request.state.id),
                status=response.status_code,
            )
        )
    )
    return response


def error(request: Request, status: int, code: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=dict(
            code=code, message=code.replace("_", " "), request_id=str(request.state.id)
        ),
    )


@app.exception_handler(Problem)
async def problem(request: Request, exc: Problem) -> JSONResponse:
    return error(request, exc.status, exc.code)


@app.exception_handler(RequestValidationError)
async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error(request, 422, "invalid_request")


@app.exception_handler(SQLAlchemyError)
async def unavailable(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    return error(request, 503, "database_unavailable")


def session(
    request: Request,
    credential: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> Iterator[Connection]:
    if not credential or len(credential.credentials) > 256:
        raise Problem(401, "invalid_credentials")
    with engine("API_URL").begin() as db:
        if os.getenv("ALDER_ONLY") == "1":
            alder.require_region(db)
        db.execute(
            text("select set_config('bridge.token',:token,true)"),
            {"token": credential.credentials},
        )
        identity = (
            db.execute(text("select * from bridge.identity()")).mappings().one_or_none()
        )
        if identity is None:
            raise Problem(401, "invalid_credentials")
        if "x-tenant-id" in request.headers and request.headers["x-tenant-id"] != str(
            identity["tenant"]
        ):
            raise Problem(403, "tenant_mismatch")
        request.state.identity = identity
        yield db


DB = Annotated[Connection, Depends(session, scope="function")]


@app.get("/live")
def live() -> dict[str, bool]:
    return {"live": True}


@app.get("/ready")
def ready() -> dict[str, bool]:
    with engine("API_URL").connect() as db:
        if os.getenv("ALDER_ONLY") == "1":
            alder.require_region(db)
        db.execute(text("select id from bridge.jobs limit 0"))
    return {"ready": True}


@app.post("/v1/incidents", status_code=202)
def submit(
    request: Request,
    response: Response,
    event: Event,
    db: DB,
    idempotency_key: Annotated[str, Header(min_length=1, max_length=128)],
) -> Accepted:
    identity = request.state.identity
    if identity.role != "source" or identity.source != event.source:
        raise Problem(403, "source_denied")
    # Optional synthetic A1 demo signature, in addition to source authentication.
    signing_key = os.environ.get("A1_SIGNATURE_KEY")
    if signing_key:
        expected = hmac.digest(
            signing_key.encode(), canonical(event).encode(), "sha256"
        ).hex()
        if len(signing_key) < 32 or not hmac.compare_digest(
            expected.encode(), request.headers.get("X-A1-Signature", "").encode()
        ):
            raise Problem(403, "invalid_signature")
    result, replay = accept(
        db, identity.tenant, event, idempotency_key, request.state.id
    )
    response.status_code = 200 if replay else 202
    return result


def fetch(db: Connection, sql: str, key: UUID) -> Any:
    row = db.execute(text(sql), dict(id=key)).mappings().one_or_none()
    if row is None:
        raise Problem(404, "not_found")
    return row


@app.get("/v1/incidents/{incident_id}")
def incident(incident_id: UUID, db: DB) -> Incident:
    return Incident.model_validate(
        fetch(
            db,
            "select id,payload,created from bridge.incidents where id=:id",
            incident_id,
        )
    )


@app.get("/v1/incidents")
def incidents(
    db: DB, limit: Annotated[int, Query(ge=1, le=100)] = 25, cursor: UUID | None = None
) -> Page:
    rows = (
        db.execute(
            text("""select id,payload,created from bridge.incidents where
        cast(:cursor as uuid) is null or id>cast(:cursor as uuid) order by id limit :n"""),
            dict(cursor=cursor, n=limit + 1),
        )
        .mappings()
        .all()
    )
    items = [Incident.model_validate(row) for row in rows[:limit]]
    return Page(items=items, next_cursor=items[-1].id if len(rows) > limit else None)


@app.get("/v1/jobs/{job_id}")
def job(job_id: UUID, db: DB) -> Job:
    return Job.model_validate(
        fetch(
            db,
            "select id,incident,state,attempt,result from bridge.jobs where id=:id",
            job_id,
        )
    )


class Finding(Answer):
    review_required: bool = False
    abstention_reason: str | None = None
    claims: list[dict[str, str]] = []
    model: str
    prompt: str
    embedding: str
    fixture_tokens: list[int]
    model_tokens: list[int] | None = None
    cost_usd: float


@app.post("/v1/documents", status_code=201, response_model=Receipt)
def ingest(item: Upload, request: Request, db: DB) -> Receipt | JSONResponse:
    if request.state.identity.role != "manager":
        raise Problem(403, "manager_required")
    tenant = request.state.identity.tenant
    try:
        with db.begin_nested():
            result = publish(db, tenant, item, encoder())
    except ProviderError:
        failed = db.scalar(
            text("insert into bridge.ingestions(tenant) values(:t) returning id"),
            {"t": tenant},
        )
        response = error(request, 503, "embedding_unavailable")
        response.headers["Location"] = f"/v1/ingestions/{failed}"
        return response
    db.execute(
        text("""insert into bridge.ingestions(tenant,id,revision_job) values(:t,:id,:id)
               on conflict do nothing"""),
        {"t": tenant, "id": result.ingestion},
    )
    return result


class FailedIngestion(BaseModel):
    ingestion: UUID
    status: str = "failed"


@app.get("/v1/ingestions/{key}")
def ingestion(key: UUID, db: DB) -> Receipt | FailedIngestion:
    row = fetch(
        db,
        """select j.id as ingestion,r.document,r.version,r.digest,r.model,
        case when r.version is null then 'failed' when d.current_version=r.version then 'published'
        else 'superseded' end status from bridge.ingestions j
        left join bridge.revisions r on r.tenant=j.tenant and r.ingestion=j.revision_job
        left join bridge.documents d on r.tenant=d.tenant and r.document=d.id where j.id=:id""",
        key,
    )
    if row["status"] == "failed":
        return FailedIngestion(ingestion=key)
    return Receipt.model_validate(row)


@app.get("/v1/documents/{key}")
def document(key: UUID, db: DB) -> Receipt:
    return Receipt.model_validate(
        fetch(
            db,
            """select r.* from bridge.revisions r join bridge.documents d
        on d.tenant=r.tenant and d.id=r.document and d.current_version=r.version where d.id=:id""",
            key,
        )
    )


@app.delete("/v1/documents/{key}", status_code=204)
def retire(key: UUID, request: Request, db: DB) -> Response:
    if request.state.identity.role != "manager":
        raise Problem(403, "manager_required")
    fetch(
        db,
        "update bridge.documents set current_version=null where id=:id returning id",
        key,
    )
    return Response(status_code=204)


@app.get("/v1/incidents/{key}/findings")
def findings(key: UUID, db: DB) -> Finding:
    return Finding.model_validate(
        fetch(db, "select data from bridge.findings where incident=:id", key)["data"]
    )


@app.get("/v1/evidence/{key}")
def evidence(key: UUID, db: DB) -> Passage:
    return Passage.model_validate(fetch(db, PASSAGES + " where c.id=:id", key))


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)
    version: int = Field(ge=1, strict=True)
    digest: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    action: dict[str, Any] | None = None
    decision: Literal["approve", "reject", "revise"]
    reason: str = Field(min_length=1, max_length=500, pattern=r"\S")


@app.get("/v1/incidents/{key}/workflow")
def workflow(key: UUID, db: DB) -> dict[str, Any]:
    return dict(
        fetch(
            db,
            """select f.incident,f.version,f.state,f.failures,f.fault,o.state as operation_state,o.operation,coalesce(r.reference,j.reference) as reference,j.fault as connector_fault,d.verdict,d.reason,d.actor,
        (select jsonb_agg(jsonb_build_object('state',h.state,'version',h.version,'time',h.created)
          order by seq) from a1.history h where h.tenant=f.tenant and h.incident=f.incident) as history
        from a1.flows f left join a1.outbox o using(tenant,incident,version)
        left join a1.remote j using(tenant,operation) left join a1.receipts r using(tenant,operation) left join a1.decisions d using(tenant,incident,version) where f.incident=:id""",
            key,
        )
    )


@app.get("/v1/incidents/{key}/proposal")
def proposal(key: UUID, db: DB) -> dict[str, Any]:
    return dict(
        fetch(
            db,
            """select p.version,p.digest,p.action from a1.proposals p
        join a1.flows f using(tenant,incident,version) where p.incident=:id""",
            key,
        )
    )


@app.post("/v1/incidents/{key}/decisions")
def decide(
    key: UUID, item: ReviewRequest, db: DB, response: Response
) -> dict[str, str]:
    if (item.digest is None) != (item.action is None) or (
        item.action is None and item.decision != "reject"
    ):
        raise Problem(422, "action_required")
    result = str(
        db.scalar(
            text(
                """select a1.review(:id,:v,:digest,cast(:action as jsonb),:choice,:reason)"""
            ),
            dict(
                id=key,
                v=item.version,
                digest=item.digest,
                action=json.dumps(item.action) if item.action is not None else None,
                choice=item.decision,
                reason=item.reason,
            ),
        )
    )
    if result not in {"replay", "recorded", "revised"}:
        raise Problem(
            {"missing": 404, "denied": 403, "stale": 412}.get(result, 409), result
        )
    response.status_code = 200 if result == "replay" else 201
    return {"status": result}


@app.post("/v1/webhooks/{source_id}", status_code=202)
async def webhook(source_id: str, request: Request, response: Response) -> Accepted:
    # One provisioned relay. The source token resolves the registered tenant via
    # bridge.identity(). Neither the relay name nor an event supplies a tenant.
    key = os.getenv("MEADOWLINE_RELAY_KEY", "")
    token = os.getenv("MEADOWLINE_SOURCE_TOKEN", "")
    stamps = request.headers.getlist("X-Bridge-Time")
    signatures = request.headers.getlist("X-Bridge-Signature")
    denied = Problem(401, "invalid_webhook")
    if (
        source_id != "meadowline"
        or len(key) < 32
        or len(token) < 32
        or key == token
        or len(stamps) != 1
        or len(signatures) != 1
        or "x-tenant-id" in request.headers
    ):
        raise denied
    stamp = stamps[0]
    if not (stamp.isascii() and stamp.isdecimal() and len(stamp) == 10):
        raise denied
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 32768:
            raise Problem(413, "payload_too_large")
        raw.extend(chunk)
    expected = hmac.digest(
        key.encode(), f"v1.{source_id}.{stamp}.".encode() + raw, "sha256"
    ).hex()
    if abs(time.time() - int(stamp)) > 300 or not hmac.compare_digest(
        expected.encode(), signatures[0].encode()
    ):
        raise denied
    try:
        event = Event.model_validate_json(raw)
    except ValidationError:
        raise Problem(422, "invalid_request") from None
    if event.source != "relay" or event.service != "checkout":
        raise Problem(403, "source_denied")
    accepted, replayed = await run_in_threadpool(
        accept_webhook, token, event, request.state.id
    )
    response.status_code = 200 if replayed else 202
    return accepted


def accept_webhook(token: str, event: Event, request_id: UUID) -> tuple[Accepted, bool]:
    with engine("API_URL").begin() as db:
        db.execute(
            text("select set_config('bridge.token',:token,true)"), {"token": token}
        )
        user = db.execute(text("select * from bridge.identity()")).one_or_none()
        if (
            not user
            or user.role != "source"
            or user.source != event.source
            or str(user.tenant) != os.getenv("MEADOWLINE_TENANT")
        ):
            raise Problem(401, "invalid_webhook")
        return accept(db, user.tenant, event, event.event_id, request_id)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard() -> HTMLResponse:
    return HTMLResponse(
        Path(__file__).with_name("dashboard.html").read_text(encoding="utf8"),
        headers={
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; form-action 'none'",
        },
    )


@app.get("/v1/b1")
def duty_queue(db: DB, response: Response) -> dict[str, object]:
    response.headers["Cache-Control"] = "no-store"
    return alder.snapshot(db)


@app.get("/v1/config")
def config_view(db: DB, response: Response) -> dict[str, object]:
    view = alder.snapshot(db)
    if not view["admin"]:
        raise Problem(403, "admin_required")
    response.headers["Cache-Control"] = "no-store"
    return {key: view[key] for key in ("revision", "region", "config", "changes")}


@app.post("/v1/config/preview")
def preview(
    profile: alder.Profile, db: DB, if_match: Annotated[int, Header()]
) -> dict[str, object]:
    return alder.configure(db, profile, if_match, None)


@app.put("/v1/config")
def activate(
    profile: alder.Profile,
    db: DB,
    if_match: Annotated[int, Header()],
    x_review_digest: Annotated[str, Header(pattern="^[0-9a-f]{64}$")],
) -> dict[str, object]:
    return alder.configure(db, profile, if_match, x_review_digest)


@app.post("/v1/b1/import")
def import_events(export: alder.Export, db: DB) -> list[str]:
    results = []
    for row in alder.normalize(export.content):
        state = db.scalar(
            text("select b1.intake(:ticket,:depot,:observed,:gateway,:carrier)"), row
        )
        if not state:
            raise Problem(409, "intake_denied")
        results.append(str(state))
    return results


@app.post("/v1/b1/{ticket}/decision")
def vote(ticket: str, decision: alder.Vote, db: DB) -> dict[str, str]:
    state = db.scalar(
        text("select b1.decide(:ticket,:digest,:approve)"),
        dict(ticket=ticket, **decision.model_dump()),
    )
    if not state:
        raise Problem(409, "decision_denied")
    return {"state": str(state)}
