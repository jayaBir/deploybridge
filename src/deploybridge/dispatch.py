"""Single transaction per local operation. Reconcile before any new send."""

import logging
import time

from pydantic import ValidationError
from sqlalchemy import text

from deploybridge.config import engine
from deploybridge.connector import Recording, TicketConnector, Work
from deploybridge.jsm import configured, remote_once
from deploybridge.orchestration import InvalidCheckpoint, resume
from deploybridge.providers import ProviderError


def dispatch_once(connector: TicketConnector = Recording()) -> str | None:
    with engine("DISPATCH_URL").begin() as db:
        row = db.execute(text("select * from a1.take()")).mappings().one_or_none()
        if not row:
            return None
        # Hold the workflow lock across rollback of *all* graph side effects.
        try:
            with db.begin_nested():
                return resume(db, Work.model_validate(dict(row)), connector)
        except Exception as exc:
            code = (
                "invalid_checkpoint"
                if isinstance(exc, (InvalidCheckpoint, ValidationError))
                else "dispatch_failure"
            )
            outcome = str(
                db.scalar(
                    text("select a1.fail_dispatch(:t,:i,:v,:step,:code)"),
                    dict(
                        t=row["t"], i=row["i"], v=row["v"], step=row["step"], code=code
                    ),
                )
            )
            propagate = isinstance(exc, ProviderError)
    # Preserve the connector failure signal after committing the retry record.
    if propagate:
        raise ProviderError("recording_crash")
    return outcome


def main() -> None:
    while True:
        try:
            local = dispatch_once()
            connector = configured()
            if connector and remote_once(connector):
                continue
            if local:
                continue
        except Exception:
            logging.warning("dispatch iteration failed")
        time.sleep(1)


if __name__ == "__main__":
    main()
