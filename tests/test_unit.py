from deploybridge.intake import canonical
from deploybridge.models import Event


def test_canonical_instant():
    body = dict(
        source="relay",
        event_id="x",
        service="checkout",
        severity="high",
        description="Synthetic timeout",
    )
    assert canonical(Event(**body, occurred_at="2026-01-01T00:00:00Z")) == canonical(
        Event(**body, occurred_at="2026-01-01T05:30:00+05:30")
    )
