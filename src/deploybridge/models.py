from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Name = Annotated[str, Field(min_length=1, max_length=128)]


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Name
    event_id: Name
    service: Name
    severity: Literal["low", "medium", "high", "critical"]
    occurred_at: AwareDatetime
    description: Annotated[str, Field(min_length=1, max_length=4096)]


class Accepted(BaseModel):
    incident_id: UUID
    run_id: UUID
    status_url: str


class Incident(BaseModel):
    id: UUID
    payload: Event
    created: datetime


class Page(BaseModel):
    items: list[Incident]
    next_cursor: UUID | None


class Job(BaseModel):
    id: UUID
    incident: UUID
    state: str
    attempt: int
    result: str | None
