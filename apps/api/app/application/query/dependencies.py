from __future__ import annotations

from typing import Any, Protocol

from app.infrastructure.events.query_event_broker import query_event_broker


class QueryEventSubscription(Protocol):
    def get(self, block: bool = True, timeout: float | None = None) -> dict[str, Any]: ...


class QuerySessionEventBroker(Protocol):
    def subscribe(self, session_id: str) -> QueryEventSubscription: ...

    def unsubscribe(self, session_id: str, subscription: Any) -> None: ...


def get_query_session_event_broker() -> QuerySessionEventBroker:
    return query_event_broker
