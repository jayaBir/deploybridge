import logging
import os
from functools import lru_cache

from psycopg import Connection
from psycopg.errors import Diagnostic
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url


def log_notice(notice: Diagnostic) -> None:
    message = notice.message_primary or ""
    if message.startswith("bridge:"):
        logging.getLogger("deploybridge.lifecycle").info(
            message.removeprefix("bridge:")
        )


def attach_logging(connection: Connection[tuple[object, ...]], record: object) -> None:
    connection.add_notice_handler(log_notice)


@lru_cache
def engine(setting: str) -> Engine:
    try:
        if os.environ["APP_ENV"] not in {"development", "test", "production"}:
            raise ValueError
        url = make_url(os.environ[setting])
        if (
            url.drivername != "postgresql+psycopg"
            or not url.database
            or not url.username
        ):
            raise ValueError
        if setting == "API_URL" and url.username != "db_api":
            raise ValueError
        if setting == "WORKER_URL" and url.username != "db_worker":
            raise ValueError
        if setting == "DISPATCH_URL" and url.username != "db_dispatch":
            raise ValueError
        pool = create_engine(
            url,
            pool_pre_ping=True,
            hide_parameters=True,
            connect_args={"connect_timeout": 5},
        )
        event.listen(pool, "connect", attach_logging)
        return pool
    except Exception:
        raise RuntimeError(f"Invalid configuration for {setting}") from None
