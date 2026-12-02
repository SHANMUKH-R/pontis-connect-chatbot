"""Logging, metrics and their export.

Logging is always on and goes to the console. Metrics and log export use OpenTelemetry and stay
off unless the process is started with OTEL_ENABLED=true, so a deployment that does not ask for
them behaves exactly as before.
"""

from pontis_chat.observability import metrics
from pontis_chat.observability.logs import APP_LOGGER, configure_logging, event

__all__ = ["APP_LOGGER", "configure_logging", "event", "metrics"]
