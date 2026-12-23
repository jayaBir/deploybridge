"""Local Meadowline connector. No outbound provider transport."""

from typing import Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Connection, text

from deploybridge.models import Incident
from deploybridge.providers import Answer


class Ticket(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    destination: Literal["MEADOW-1"] = "MEADOW-1"
    service: Literal["checkout"] = "checkout"


class Action(BaseModel):
    ticket: Ticket
    body: str


class Work(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    t: UUID
    i: UUID
    v: int
    step: Literal["approved", "rejecting", "uncertain", "waiting"]
    op: UUID | None
    snap: dict[str, object]


class TicketConnector(Protocol):
    def collect_context(self, incident: Incident) -> Ticket: ...
    def prepare_action(self, ticket: Ticket, answer: Answer) -> Action: ...
    def execute_approved(self, db: Connection, work: Work, state: str) -> str: ...
    def reconcile(self, db: Connection, work: Work, state: str) -> str: ...


def advance(db: Connection, work: Work, cmd: str, state: str) -> str:
    return str(
        db.scalar(
            text("select a1.advance(:t,:i,:v,:op,:cmd,cast(:state as jsonb))"),
            dict(t=work.t, i=work.i, v=work.v, op=work.op, cmd=cmd, state=state),
        )
    )


class Recording:
    def collect_context(self, incident: Incident) -> Ticket:
        if incident.payload.service != "checkout":
            raise ValueError("unmapped service")
        return Ticket()

    def prepare_action(self, ticket: Ticket, answer: Answer) -> Action:
        if answer.insufficient or not answer.citations:
            raise ValueError("unsupported action")
        body = "\n".join(
            [
                f"Investigation: {answer.summary}",
                *answer.probable_causes,
                "Evidence: " + ", ".join(map(str, answer.citations)),
            ]
        )
        return Action(ticket=ticket, body=body)

    def execute_approved(self, db: Connection, work: Work, state: str) -> str:
        return advance(db, work, "send", state)

    def reconcile(self, db: Connection, work: Work, state: str) -> str:
        return advance(db, work, "confirm", state)
