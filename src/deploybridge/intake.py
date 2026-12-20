import hashlib
import json
from datetime import UTC
from uuid import UUID

from sqlalchemy import Connection, text

from deploybridge.models import Accepted, Event


class Problem(Exception):
    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code


def canonical(event: Event) -> str:
    payload = event.model_dump(mode="json")
    payload["occurred_at"] = event.occurred_at.astimezone(UTC).isoformat()
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def accept(
    db: Connection, tenant: UUID, event: Event, key: str, request_id: UUID
) -> tuple[Accepted, bool]:
    body = canonical(event)
    args: dict[str, object] = dict(
        t=tenant,
        s=event.source,
        k=key,
        v=event.event_id,
        body=body,
        digest=hashlib.sha256(body.encode()).hexdigest(),
        r=request_id,
    )
    # Serialize one registered source's intake. Unrelated sources remain independent.
    db.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:namespace,0))"),
        {"namespace": f"{tenant}/{event.source}"},
    )
    old = db.execute(
        text("""select i.id,i.fingerprint,i.event_id from bridge.incidents i
      where tenant=:t and source=:s and (event_id=:v or id in
      (select incident from bridge.deliveries where tenant=:t and source=:s and key=:k))"""),
        args,
    ).all()
    if len(old) > 1 or (
        old
        and (old[0].fingerprint != args["digest"] or old[0].event_id != event.event_id)
    ):
        raise Problem(409, "idempotency_conflict")
    args["i"] = (
        old[0].id
        if old
        else db.scalar(
            text("""insert into bridge.incidents(tenant,source,event_id,fingerprint,payload)
        values(:t,:s,:v,:digest,cast(:body as jsonb)) returning id"""),
            args,
        )
    )
    db.execute(
        text("""insert into bridge.deliveries(tenant,source,key,incident)
        values(:t,:s,:k,:i) on conflict do nothing"""),
        args,
    )
    args["j"] = db.scalar(
        text("select id from bridge.jobs where tenant=:t and incident=:i")
        if old
        else text(
            "insert into bridge.jobs(tenant,incident,correlation) values(:t,:i,:r) returning id"
        ),
        args,
    )
    for kind in (
        ["incident_duplicate"] if old else ["incident_acceptance", "job_creation"]
    ):
        db.execute(
            text("""insert into bridge.audit(tenant,incident,job,correlation,event)
        values(:t,:i,:j,:r,:kind)"""),
            {**args, "kind": kind},
        )
    return Accepted.model_validate(
        dict(
            incident_id=args["i"], run_id=args["j"], status_url=f"/v1/jobs/{args['j']}"
        )
    ), bool(old)
