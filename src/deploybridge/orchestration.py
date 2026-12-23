"""A1 StateGraph. Only control state enters native checkpoints."""

import json
from typing import Any, Literal, cast
from uuid import UUID

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import CheckpointMetadata
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from langsmith import tracing_context
from pydantic import BaseModel, ConfigDict, TypeAdapter
from sqlalchemy import Connection, text

from deploybridge.config import engine
from deploybridge.connector import Recording, TicketConnector, Work, advance
from deploybridge.investigate import (
    Lease,
    authorized_evidence,
    collect_context,
    persist,
    publishable,
    scope,
)
from deploybridge.models import Incident
from deploybridge.providers import (
    Answer,
    Context,
    Encoder,
    Extractive,
    Generator,
    ProviderError,
)


class State(BaseModel):
    model_config = ConfigDict(extra="forbid")
    incident: str
    phase: Literal[
        "initial",
        "collected",
        "retrieved",
        "generated",
        "validated",
        "waiting",
        "needs_evidence",
        "manual_review",
        "approved",
        "rejecting",
        "uncertain",
        "expired",
        "rejected",
        "blocked",
        "completed",
        "expiring",
    ] = "initial"


class Analysis:
    def __init__(
        self, lease: Lease, owner: UUID, encoder: Encoder, generator: Generator
    ):
        self.lease = lease
        self.owner = owner
        self.encoder = encoder
        self.generator = generator
        self.incident: Incident
        self.context: Context
        self.result: dict[str, object]
        self.answer: Answer
        self.body: str | None = None

    def collect(self) -> None:
        incident = collect_context(self.lease, self.owner)
        if incident is None:
            raise ProviderError("lost_lease")
        self.incident = incident

    def retrieve(self) -> None:
        self.context = authorized_evidence(
            self.lease, self.owner, self.incident, self.encoder
        )

    def validate(self) -> str:
        self.answer = Answer.model_validate(
            {k: self.result[k] for k in Answer.model_fields}
        )
        if self.answer.insufficient:
            return (
                "needs_evidence"
                if self.result["abstention_reason"] == "insufficient_evidence"
                else "manual_review"
            )
        claims = cast(list[dict[str, str]], self.result["claims"])
        if not claims or sorted(c["citation"] for c in claims) != sorted(
            map(str, self.answer.citations)
        ):
            raise ProviderError("citation_set")
        for claim in claims:
            key = UUID(claim["citation"])
            if (
                self.context.evidence.get(key) != claim["quote"]
                or self.context.kind(key) != claim["kind"]
            ):
                raise ProviderError("invalid_claim")
        if self.incident.payload.service != "checkout":
            return "manual_review"
        with engine("WORKER_URL").begin() as db:
            scope(db, self.lease, self.owner)
            if not db.scalar(text("select a1.mapped()")):
                return "manual_review"
        return "validated"


def graph(
    saver: InMemorySaver,
    connector: TicketConnector,
    analysis: Analysis | None = None,
    dispatch: tuple[Connection, Work] | None = None,
) -> CompiledStateGraph[State, None, State, State]:
    builder = StateGraph(State)

    def collect(state: State) -> dict[str, str]:
        assert analysis
        analysis.collect()
        return {"incident": str(analysis.incident.id), "phase": "collected"}

    def retrieve(state: State) -> dict[str, str]:
        assert analysis
        analysis.retrieve()
        return {"phase": "retrieved"}

    def generate(state: State) -> dict[str, str]:
        assert analysis
        analysis.result = publishable(analysis.generator, analysis.context)
        return {"phase": "generated"}

    def validate(state: State) -> dict[str, str]:
        assert analysis
        return {"phase": analysis.validate()}

    def propose(state: State) -> dict[str, str]:
        assert analysis
        ticket = connector.collect_context(analysis.incident)
        analysis.body = connector.prepare_action(ticket, analysis.answer).body
        return {"phase": "waiting"}

    def review(state: State) -> dict[str, str]:
        signal = interrupt({"incident": state.incident, "review": "required"})
        if (
            not dispatch
            or signal != dispatch[1].step
            or str(dispatch[1].i) != state.incident
        ):
            raise RuntimeError("missing domain decision")
        return {"phase": "expiring" if signal == "waiting" else signal}

    def send(state: State) -> dict[str, str]:
        assert dispatch
        return {"phase": connector.execute_approved(*dispatch, state.model_dump_json())}

    def receipt(state: State) -> dict[str, str]:
        assert dispatch
        return {"phase": connector.reconcile(*dispatch, state.model_dump_json())}

    def close(state: State) -> dict[str, str]:
        assert dispatch
        return {
            "phase": advance(
                *dispatch,
                "reject" if state.phase == "rejecting" else "expire",
                state.model_dump_json(),
            )
        }

    builder.add_node("collect", collect)
    builder.add_node("evidence", retrieve)
    builder.add_node("generate", generate)
    builder.add_node("validate", validate)
    builder.add_node("propose", propose)
    builder.add_node("review", review)
    builder.add_node("dispatch", send)
    builder.add_node("reconcile_receipt", receipt)
    builder.add_node("close", close)
    builder.add_edge(START, "collect")
    builder.add_edge("collect", "evidence")
    builder.add_edge("evidence", "generate")
    builder.add_edge("generate", "validate")
    builder.add_conditional_edges(
        "validate",
        lambda s: s.phase,
        {"validated": "propose", "manual_review": END, "needs_evidence": END},
    )
    builder.add_edge("propose", "review")
    builder.add_conditional_edges(
        "review",
        lambda s: s.phase,
        {
            "approved": "dispatch",
            "uncertain": "reconcile_receipt",
            "rejecting": "close",
            "expiring": "close",
        },
    )
    for node in ("dispatch", "reconcile_receipt", "close"):
        builder.add_edge(node, END)
    return builder.compile(checkpointer=saver)


def settings(thread: str) -> RunnableConfig:
    return {"configurable": {"thread_id": thread, "checkpoint_ns": ""}}


def run_graph(
    lease: Lease, owner: UUID, encoder: Encoder, generator: Generator = Extractive()
) -> bool:
    from deploybridge.worker import transition

    if not transition(lease, owner, "renew"):
        return False
    analysis = Analysis(lease, owner, encoder, generator)
    saver = InMemorySaver()
    config = settings(str(lease[1]))
    with tracing_context(enabled=False):
        app = graph(saver, Recording(), analysis)
        app.invoke(State(incident=""), config)
        state = app.get_state(config)
    phase = State.model_validate(state.values).phase
    if phase == "waiting" and (state.next != ("review",) or not state.interrupts):
        raise RuntimeError("review did not interrupt")
    saved = saver.get_tuple(config)
    if not saved:
        raise RuntimeError("missing checkpoint")
    snapshot = json.dumps(
        dict(checkpoint=saved.checkpoint, metadata=saved.metadata, thread=str(lease[1]))
    )
    return persist(
        lease,
        owner,
        analysis.incident.id,
        analysis.result,
        encoder,
        snapshot,
        phase,
        analysis.body,
    )


class InvalidCheckpoint(Exception):
    """Checkpoint shape or graph position cannot safely be restored."""


def resume(db: Connection, work: Work, connector: TicketConnector) -> str:
    # Restore the committed pre-interrupt channel versions. The review node
    # replays only the interrupt, with a signal from the locked workflow row.
    try:
        saved: dict[str, Any] = dict(work.snap)
        config = settings(str(UUID(saved["thread"])))
        saver = InMemorySaver()
        metadata = TypeAdapter(CheckpointMetadata).validate_python(saved["metadata"])
        cp = saved["checkpoint"]
        UUID(cp["id"])
        channels = cp["channel_values"]
        if (
            channels["incident"] != str(work.i)
            or channels["phase"] != "waiting"
            or metadata.get("source") != "loop"
            or metadata.get("step", -1) < 0
            or not isinstance(cp["versions_seen"], dict)
        ):
            raise InvalidCheckpoint()
        saver.put(config, cp, metadata, cp["channel_versions"])
        with tracing_context(enabled=False):
            app = graph(saver, connector, dispatch=(db, work))
            if app.get_state(config).next != ("review",):
                raise InvalidCheckpoint()
    except (ValueError, AttributeError, KeyError, TypeError) as exc:
        raise InvalidCheckpoint() from exc
    with tracing_context(enabled=False):
        result = app.invoke(Command(resume=work.step), config)
    phase = State.model_validate(result).phase
    if (
        phase
        not in {
            "completed",
            "blocked",
            "expired",
            "rejected",
            "manual_review",
            "uncertain",
        }
        or phase == work.step
    ):
        raise InvalidCheckpoint()
    return phase
