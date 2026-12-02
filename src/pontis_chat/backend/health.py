"""Whether the database answers, checked at most once every few seconds."""

import logging
import threading
import time

from sqlalchemy import text
from sqlalchemy.engine import Engine

from pontis_chat.observability.logs import event

logger = logging.getLogger(__name__)


class DatabaseHealth:
    """Pings the database and remembers the result briefly.

    The result is shared by the public /health/db route and the metrics export, so neither a
    burst of callers nor a short export interval turns into a burst of database connections.
    """

    def __init__(self, engine: Engine, ttl_seconds: float = 15.0) -> None:
        self._engine = engine
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._checked_at = 0.0
        self._result: tuple[bool, float] = (False, 0.0)

    def check(self) -> tuple[bool, float]:
        """Return (database answered, seconds the ping took)."""
        with self._lock:
            if self._checked_at and time.monotonic() - self._checked_at < self._ttl:
                return self._result
            started = time.perf_counter()
            try:
                with self._engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
                answered = True
            except Exception as error:  # noqa: BLE001  any failure means "not healthy"
                answered = False
                # The error type only: a driver message can contain the connection address.
                event(logger, logging.ERROR, "database_ping_failed", error=type(error).__name__)
            seconds = time.perf_counter() - started
            if answered:
                event(logger, logging.DEBUG, "database_ping", seconds=seconds)
            self._result = (answered, seconds)
            self._checked_at = time.monotonic()
            return self._result
