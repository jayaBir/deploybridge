"""Local regional simulator. Never imports a provider or loads an external credential."""

import logging
import os
import time

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from deploybridge.alder import SimulatedServiceNow
from deploybridge.config import engine


def process(region: str) -> None:
    with engine("DISPATCH_URL").connect() as db:
        work = db.execute(
            text("select * from b1.work(:region)"), dict(region=region)
        ).all()
    if not work:
        raise RuntimeError("Missing regional installation")
    adapter = SimulatedServiceNow(work[0].customer, region)
    adapter.purge()
    for row in work:
        if row.incident:
            adapter.assign(row.incident)


if __name__ == "__main__":
    if os.environ["APP_ENV"] not in {"development", "test"}:
        raise SystemExit("Local simulation only")
    while True:
        try:
            process(os.environ["ALDER_REGION"])
        except SQLAlchemyError:
            logging.warning("Regional database unavailable")
        time.sleep(10)
