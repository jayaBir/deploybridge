"""Single transaction per local operation. Reconcile before any new send."""

import logging
import time

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from deploybridge.config import engine
from deploybridge.connector import Recording, TicketConnector, Work
from deploybridge.orchestration import resume


def dispatch_once(connector: TicketConnector = Recording()) -> str | None:
    with engine("DISPATCH_URL").begin() as db:
        row = db.execute(text("select * from a1.take()")).mappings().one_or_none()
        if not row:
            return None
        return resume(db, Work.model_validate(dict(row)), connector)


def main() -> None:
    while True:
        try:
            if dispatch_once():
                continue
        except SQLAlchemyError:
            logging.warning("dispatch transaction failed")
        time.sleep(1)


if __name__ == "__main__":
    main()
