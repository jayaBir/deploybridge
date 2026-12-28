"""Fixed Alder Quay contract. Only normalized, non-identifying fields reach SQL."""

import csv
import json
import os
import re
from datetime import UTC, datetime
from io import StringIO
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text

from deploybridge.config import engine
from deploybridge.intake import Problem

PLAYBOOK = "Gateway fault with healthy carrier: escalate to depot operations."
HEADER = ["ticket", "depot", "time", "gateway", "carrier", "driver"]


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    region: Literal["eu-west-1"]
    days: int = Field(ge=1, le=7)
    depots: dict[
        Literal["NORTH", "SOUTH", "N01", "S01"], Literal["OPS-NORTH", "OPS-SOUTH"]
    ] = Field(min_length=1)
    playbook: str = Field(max_length=128)


class Export(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(max_length=32768)


class Vote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    digest: str = Field(pattern="^[0-9a-f]{64}$")
    approve: bool


def normalize(content: str) -> list[dict[str, str | datetime]]:
    rows: list[dict[str, str | datetime]] = []
    try:
        reader = csv.reader(StringIO(content, newline=""), strict=True)
        if next(reader) != HEADER:
            raise ValueError
        for ticket, depot, stamp, gateway, carrier, driver in reader:
            if (
                len(rows) >= 100
                or not re.fullmatch(r"INC[0-9]{7}", ticket)
                or depot not in {"N01", "S01", "NORTH", "SOUTH"}
                or not re.fullmatch(
                    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:[.][0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})",
                    stamp,
                )
                or gateway not in {"healthy", "fault", "unknown"}
                or carrier not in {"healthy", "outage", "unknown"}
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", driver)
            ):
                raise ValueError
            rows.append(
                dict(
                    ticket=ticket,
                    depot=depot,
                    observed=datetime.fromisoformat(stamp).astimezone(UTC),
                    gateway=gateway,
                    carrier=carrier,
                )
            )
        if rows:
            return rows
    except (csv.Error, ValueError, OverflowError, StopIteration):
        pass
    raise Problem(422, "invalid_export")


def require_region(db: Connection, tenant: UUID | None = None) -> UUID:
    installed = db.scalar(text("select b1.regional()"))
    if not isinstance(installed, UUID) or (tenant is not None and installed != tenant):
        raise Problem(503, "regional_database_mismatch")
    return installed


def snapshot(db: Connection) -> dict[str, object]:
    view = db.scalar(text("select b1.dashboard()"))
    if not isinstance(view, dict):
        raise Problem(403, "roster_required")
    for case in view["queue"]:
        if case["state"] == "stale":
            case["reason"] = (
                "Configuration changed. This proposal is no longer actionable."
            )
    return view


def configure(
    db: Connection, profile: Profile, prior: int, confirmation: str | None
) -> dict[str, object]:
    if not 0 <= prior < 2147483647:
        raise Problem(422, "invalid_revision")
    result = db.scalar(
        text("select b1.configure(cast(:spec as jsonb),:prior,:confirmation)"),
        dict(
            spec=json.dumps(profile.model_dump()),
            prior=prior,
            confirmation=confirmation,
        ),
    )
    if not isinstance(result, dict):
        raise Problem(409, "configuration_denied")
    return result


class SimulatedServiceNow:
    """Explicit operator calls only. Re-entry after an uncertain result is lookup-only."""

    def __init__(self, tenant: UUID, region: str, *, dedicated: bool = False) -> None:
        self.dedicated = dedicated or os.getenv("ALDER_ONLY") == "1"
        self.tenant = tenant
        self.region = region

    def assign(
        self,
        ticket: str,
        fault: Literal["none", "lost", "ambiguous", "renewal"] = "none",
    ) -> str:
        with engine("DISPATCH_URL").begin() as db:
            if self.dedicated:
                require_region(db, self.tenant)
            state = db.scalar(
                text("select b1.simulate(:tenant,:ticket,:region,:fault)"),
                dict(
                    tenant=self.tenant, ticket=ticket, region=self.region, fault=fault
                ),
            )
            return str(state or "denied")

    def purge(self) -> int:
        with engine("DISPATCH_URL").begin() as db:
            if self.dedicated:
                require_region(db, self.tenant)
            count = db.scalar(
                text("select b1.purge(:tenant,:region)"),
                dict(tenant=self.tenant, region=self.region),
            )
            if count is None:
                raise Problem(403, "region_denied")
            return int(count)
