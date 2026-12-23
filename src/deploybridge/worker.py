import logging
import os
import time
from uuid import UUID, uuid4

from sqlalchemy import text

from deploybridge.config import engine
from deploybridge.providers import ProviderError, encoder


def claim(owner: UUID) -> tuple[UUID, UUID, int] | None:
    with engine("WORKER_URL").begin() as db:
        row = db.execute(text("select * from bridge.claim(:w)"), {"w": owner}).first()
        return (row[0], row[1], row[2]) if row else None


def transition(lease: tuple[UUID, UUID, int], owner: UUID, action: str) -> bool:
    tenant, job, epoch = lease
    with engine("WORKER_URL").begin() as db:
        return bool(
            db.scalar(
                text("select bridge.transition(:t,:j,:w,:e,:a)"),
                dict(t=tenant, j=job, w=owner, e=epoch, a=action),
            )
        )


def run_once(owner: UUID) -> bool:
    lease = claim(owner)
    if not lease:
        return False
    if os.getenv("INVESTIGATION_MODE") in ("rag", "a1"):
        from deploybridge.investigate import investigate

        if os.getenv("INVESTIGATION_MODE") == "a1":
            from deploybridge.orchestration import run_graph

            investigate = run_graph
        try:
            if os.getenv("GENERATION_PROVIDER") == "llama-local":
                from deploybridge.local_llm import LocalLLM

                return investigate(lease, owner, encoder(), LocalLLM())
            return investigate(lease, owner, encoder())
        except ProviderError:
            transition(lease, owner, "retry")
            return False
    # Phase 1's deterministic handler only records the simulated completion.
    return transition(lease, owner, "complete")


def main() -> None:
    from sqlalchemy.exc import SQLAlchemyError

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    engine("WORKER_URL")
    owner = uuid4()
    while True:
        try:
            if run_once(owner):
                continue
        except SQLAlchemyError:
            logging.warning('{"event":"worker_database_unavailable"}')
        time.sleep(1)


if __name__ == "__main__":
    main()
