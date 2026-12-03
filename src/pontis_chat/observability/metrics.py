"""The application's own measurements.

Every function here does nothing until ``start`` is called, which happens only when telemetry is
switched on. Labels come from small fixed sets (mode, status, reply type, topic), never from
anything a visitor typed.
"""

from collections.abc import Callable
from typing import Any

_instruments: dict[str, Any] | None = None
_probes: dict[str, Callable[[], Any] | None] = {"database": None, "knowledge_base": None}


def enabled() -> bool:
    return _instruments is not None


def watch_database(check: Callable[[], tuple[bool, float]] | None) -> None:
    """Register the function that says whether the database answers, and how fast."""
    _probes["database"] = check


def watch_knowledge_base(count: Callable[[], int] | None) -> None:
    """Register the function that returns how many passages are indexed."""
    _probes["knowledge_base"] = count


# Flags that describe a question instead of reporting a check: its language, that a translation was
# added, that a page came from the meaning search. They stay in the log line and out of the
# "safety checks that fired" count.
_NOT_CHECKS = frozenset({"language", "translated", "found_by_meaning"})


def flag_names(flags: list[str]) -> list[str]:
    """Reduce reply flags to their names: ``pii_redacted:email,phone`` becomes ``pii_redacted``."""
    return sorted({flag.split(":", 1)[0] for flag in flags if not flag.startswith("reply_type:")})


def chat_answered(
    *,
    mode: str,
    status: str,
    reply_type: str,
    topic: str,
    answerable: bool | None,
    seconds: float,
    input_tokens: int,
    output_tokens: int,
    flags: list[str],
) -> None:
    if _instruments is None:
        return
    answered = "unknown" if answerable is None else ("yes" if answerable else "no")
    _instruments["requests"].add(1, {"mode": mode, "status": status, "reply_type": reply_type, "answerable": answered})
    _instruments["duration"].record(seconds, {"mode": mode, "status": status})
    _instruments["topics"].add(1, {"topic": topic})
    if input_tokens:
        _instruments["tokens"].add(input_tokens, {"direction": "input"})
    if output_tokens:
        _instruments["tokens"].add(output_tokens, {"direction": "output"})
    for name in flag_names(flags):
        if name not in _NOT_CHECKS:
            _instruments["flags"].add(1, {"flag": name})


def rate_limited(limit: str) -> None:
    """Count a refused request. ``limit`` is per_minute, visitor_daily or daily."""
    if _instruments is not None:
        _instruments["rate_limited"].add(1, {"limit": limit})


def start(meter: Any) -> None:
    """Create the instruments on an OpenTelemetry meter. Called once, by the telemetry setup."""
    global _instruments
    from opentelemetry.metrics import Observation

    def database_up(_options: Any) -> list[Any]:
        check = _probes["database"]
        return [Observation(1 if check()[0] else 0)] if check else []

    def database_ping(_options: Any) -> list[Any]:
        check = _probes["database"]
        return [Observation(check()[1])] if check else []

    def knowledge_base_size(_options: Any) -> list[Any]:
        count = _probes["knowledge_base"]
        return [Observation(count())] if count else []

    meter.create_observable_gauge("pontis.app.up", callbacks=[lambda _options: [Observation(1)]], description="1 while the application is running and reporting")
    meter.create_observable_gauge("pontis.db.up", callbacks=[database_up], description="1 when the database answers a ping, 0 when it does not")
    meter.create_observable_gauge("pontis.db.ping.duration", callbacks=[database_ping], unit="s", description="Time the last database ping took")
    meter.create_observable_gauge("pontis.kb.passages", callbacks=[knowledge_base_size], description="Passages in the search index")
    _instruments = {
        "requests": meter.create_counter("pontis.chat.requests", description="Questions answered, by mode, status, reply type and whether the website could answer"),
        "duration": meter.create_histogram("pontis.chat.duration", unit="s", description="Time to answer one question"),
        "topics": meter.create_counter("pontis.chat.topics", description="Questions by topic"),
        "tokens": meter.create_counter("pontis.chat.tokens", description="Model tokens used, input and output"),
        "flags": meter.create_counter("pontis.chat.flags", description="Safety checks that fired, by name"),
        "rate_limited": meter.create_counter("pontis.requests.rate_limited", description="Requests refused by a limit"),
    }
