"""JSM Cloud only. No Jira HTTP requests run inside a database transaction."""

import base64
import hmac
import json
import os
import re
import time
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import text

from deploybridge.config import engine


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    cloud: UUID
    issue: str = Field(pattern=r"^[1-9][0-9]{0,18}$")
    ticket: str = Field(pattern=r"^[A-Z][A-Z0-9]{0,30}-[1-9][0-9]{0,12}$")
    account: str = Field(min_length=1, max_length=128)


class Permit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tenant: UUID
    target: Target
    operation: UUID
    digest: str = Field(pattern="^[a-f0-9]{64}$")


class Credential(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)
    target: Target
    email: SecretStr
    token: SecretStr
    expires: int
    revoked: bool


class Fault(Exception):
    def __init__(self, code: str, delay: int = 2):
        self.code = code
        self.delay = delay
        super().__init__(code)


@dataclass(frozen=True, repr=False)
class Comment:
    body: str
    marker: str


class JSM:
    def __init__(self, permit: Permit, credential: Path):
        self.permit = permit
        self.credential = credential

    def _authorization(self) -> str:
        try:
            c = Credential.model_validate_json(self.credential.read_bytes())
            if (
                c.target != self.permit.target
                or c.revoked
                or c.expires <= time.time() + 10
                or not c.email.get_secret_value()
                or not c.token.get_secret_value()
            ):
                raise Fault("auth")
            value = c.email.get_secret_value() + ":" + c.token.get_secret_value()
            return "Basic " + base64.b64encode(value.encode()).decode()
        except Exception:
            raise Fault("auth") from None

    def _request(
        self,
        suffix: str = "",
        body: str | None = None,
        *,
        identity: bool = False,
        pinned: SecretStr | None = None,
    ) -> dict[str, Any]:
        target = self.permit.target
        path = (
            f"/ex/jira/{target.cloud}/rest/servicedeskapi/request/{target.issue}"
            + suffix
        )
        if identity:
            path = f"/ex/jira/{target.cloud}/rest/api/3/myself"
        current = self._authorization()
        if body is not None and (identity or pinned is None or suffix != "/comment"):
            raise Fault("denied")
        if pinned is not None:
            if not hmac.compare_digest(current, pinned.get_secret_value()):
                raise Fault("auth")
            current = pinned.get_secret_value()
        headers = {"Authorization": current, "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps({"body": body, "public": False}).encode()
            headers["Content-Type"] = "application/json"
        conn = HTTPSConnection("api.atlassian.com", timeout=6)
        try:
            conn.request("POST" if data else "GET", path, data, headers)
            r = conn.getresponse()
            if r.status in (401, 403):
                raise Fault("auth")
            if r.status == 429:
                wait = r.getheader("Retry-After") or "5"
                raise Fault(
                    "rate",
                    max(1, int(wait)) if re.fullmatch("[0-9]{1,5}", wait) else 3601,
                )
            if r.status != (201 if data else 200):
                raise Fault("transport" if r.status >= 500 else "invalid")
            raw = r.read(524289)
            if len(raw) > 524288:
                raise Fault("invalid")
            value = json.loads(raw)
            if not isinstance(value, dict):
                raise Fault("invalid")
            return value
        except (OSError, HTTPException):
            raise Fault("transport") from None
        except (ValueError, RecursionError):
            raise Fault("invalid") from None
        finally:
            conn.close()

    def collect_context(self) -> Target:
        value = self._request()
        t = self.permit.target
        if value.get("issueId") != t.issue or value.get("issueKey") != t.ticket:
            raise Fault("denied")
        return t

    def prepare_action(
        self, t: UUID, k: UUID, digest: str, payload: dict[str, Any]
    ) -> Comment:
        if (
            t != self.permit.tenant
            or k != self.permit.operation
            or digest != self.permit.digest
            or payload.get("schema") != 2
            or payload.get("operation") != str(k)
            or payload.get("public") is not False
            or payload.get("kind") != "internal_comment"
            or payload.get("jsm") != self.permit.target.model_dump(mode="json")
        ):
            raise Fault("denied")
        marker = f"[DeployBridge:{k}]"
        return Comment(payload["body"] + "\n" + marker, marker)

    def _verify(self, value: dict[str, Any], action: Comment) -> str:
        cid = value.get("id")
        author = value.get("author")
        if (
            not isinstance(cid, str)
            or not re.fullmatch(r"[1-9][0-9]{0,18}", cid)
            or value.get("body") != action.body
            or value.get("public") is not False
            or not isinstance(author, dict)
            or author.get("accountId") != self.permit.target.account
        ):
            raise Fault("ambiguous")
        return cid

    def verify_identity(self) -> SecretStr:
        # Per-attempt only. Never cache the provider profile or persist the header.
        pinned = SecretStr(self._authorization())
        user = self._request(identity=True, pinned=pinned)
        if (
            user.get("active") is not True
            or user.get("accountId") != self.permit.target.account
        ):
            raise Fault("auth")
        return pinned

    def execute_approved(self, action: Comment, pinned: SecretStr) -> str:
        return self._verify(
            self._request("/comment", action.body, pinned=pinned), action
        )

    def reconcile(self, action: Comment) -> str:
        start = 0
        matches = []
        for _ in range(6):
            page = self._request(f"/comment?start={start}&limit=50")
            values = page.get("values")
            if (
                not isinstance(values, list)
                or page.get("start") != start
                or page.get("size") != len(values)
                or len(values) > 50
            ):
                raise Fault("ambiguous")
            for item in values:
                if not isinstance(item, dict) or not isinstance(item.get("body"), str):
                    raise Fault("ambiguous")
                if action.marker in item["body"]:
                    matches.append(self._verify(item, action))
            if page.get("isLastPage") is True:
                break
            if not values or page.get("isLastPage") is not False:
                raise Fault("ambiguous")
            start += len(values)
        else:
            raise Fault("ambiguous")
        if len(matches) != 1:
            raise Fault("ambiguous")
        cid = matches[0]
        if self._verify(self._request("/comment/" + cid), action) != cid:
            raise Fault("ambiguous")
        return cid


def configured() -> JSM | None:
    if not os.getenv("JSM_PERMIT_FILE"):
        return None
    return JSM(
        Permit.model_validate_json(Path(os.environ["JSM_PERMIT_FILE"]).read_bytes()),
        Path(os.environ["JSM_CREDENTIAL_FILE"]),
    )


def remote_once(connector: JSM) -> str | None:
    pool = engine("DISPATCH_URL")
    with pool.begin() as db:
        row = db.execute(
            text("select * from a1.claim_remote(:tenant,:op)"),
            dict(tenant=connector.permit.tenant, op=connector.permit.operation),
        ).one_or_none()
    if not row:
        return None
    args = dict(t=row._mapping["t"], k=row.k, e=row.e)
    delay = 2**row.e
    cid = None
    code = "verified"
    sent = False
    try:
        action = connector.prepare_action(
            row._mapping["t"], row.k, row.hash, row.payload
        )
        connector.collect_context()
        expected = None
        if not row.lookup:
            pinned = connector.verify_identity()
            with pool.begin() as db:
                if not db.scalar(text("select a1.begin_post(:t,:k,:e)"), args):
                    raise Fault("denied")
            sent = True
            expected = connector.execute_approved(action, pinned)
        cid = connector.reconcile(action)
        if expected and expected != cid:
            raise Fault("ambiguous")
    except Fault as exc:
        code = exc.code
        delay = max(delay, exc.delay)
        if sent and code in ("transport", "invalid"):
            code = "unknown"
    except Exception:
        code = "unknown" if sent else "invalid"
    with pool.begin() as db:
        return str(
            db.scalar(
                text("select a1.finish_remote(:t,:k,:e,:code,:delay,:cid)"),
                {**args, "code": code, "delay": delay, "cid": cid},
            )
        )
