"""Application logging: one console handler, and one line format that tools can parse.

Privacy rule for every log line, at every level: never the member's question, earlier questions,
the answer, a search query, tool input or output, a token, or a visitor address. Log names,
counts, flags and durations only.
"""

import logging
from typing import Any

APP_LOGGER = "pontis_chat"
_MARK = "_pontis_console"


def configure_logging(level: str = "INFO") -> None:
    """Set the level for the application's loggers and print them to the console, once."""
    logger = logging.getLogger(APP_LOGGER)
    logger.setLevel(getattr(logging, str(level).strip().upper(), None) or logging.INFO)
    if not any(getattr(handler, _MARK, False) for handler in logger.handlers):
        console = logging.StreamHandler()
        console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        setattr(console, _MARK, True)
        logger.addHandler(console)


def _value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.3f}".rstrip("0").rstrip(".")
    if isinstance(value, (list, tuple, set, frozenset)):
        return ",".join(str(item) for item in value) or "none"
    text = str(value)
    return f'"{text}"' if " " in text else text


def event(logger: logging.Logger, level: int, name: str, **fields: Any) -> None:
    """Log one event as ``event=name key=value ...`` so it reads well and parses as logfmt."""
    if logger.isEnabledFor(level):
        parts = [f"event={name}", *(f"{key}={_value(value)}" for key, value in fields.items() if value is not None)]
        logger.log(level, "%s", " ".join(parts))
