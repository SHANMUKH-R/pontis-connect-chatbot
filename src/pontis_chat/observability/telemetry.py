"""Export metrics and logs with OpenTelemetry (OTLP over HTTP).

Where they go is set by the standard variables: OTEL_EXPORTER_OTLP_ENDPOINT (for example the local
collector at http://127.0.0.1:4318, or a hosted OTLP gateway), OTEL_EXPORTER_OTLP_HEADERS for a
hosted gateway's credentials, and OTEL_SERVICE_NAME. The OpenTelemetry packages are imported only
here, and only when telemetry is switched on.
"""

import logging
import os

from fastapi import FastAPI

from pontis_chat.observability import metrics
from pontis_chat.observability.logs import APP_LOGGER, event

logger = logging.getLogger(__name__)
_started = False


def start_telemetry(app: FastAPI) -> None:
    """Send this process's metrics and application logs to the configured OTLP endpoint."""
    global _started
    from opentelemetry import metrics as otel_metrics
    from opentelemetry._logs import set_logger_provider
    from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
    from opentelemetry.exporter.otlp.proto.http.metric_exporter import (
        OTLPMetricExporter,
    )
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
    from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource

    if not _started:
        resource = Resource.create({"service.name": os.environ.get("OTEL_SERVICE_NAME", "pontis-chat")})
        # Every 15 seconds unless the standard variable says otherwise, so dashboards feel live.
        interval = None if os.environ.get("OTEL_METRIC_EXPORT_INTERVAL") else 15_000
        reader = PeriodicExportingMetricReader(OTLPMetricExporter(), export_interval_millis=interval)
        meter_provider = MeterProvider(metric_readers=[reader], resource=resource)
        otel_metrics.set_meter_provider(meter_provider)
        metrics.start(meter_provider.get_meter(APP_LOGGER))

        logger_provider = LoggerProvider(resource=resource)
        logger_provider.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
        set_logger_provider(logger_provider)
        # Only the application's own loggers are exported. The web server's access log carries
        # visitor addresses and stays on the console.
        logging.getLogger(APP_LOGGER).addHandler(LoggingHandler(level=logging.NOTSET, logger_provider=logger_provider))
        _started = True

    # Request counts and response times for every route.
    FastAPIInstrumentor.instrument_app(app, meter_provider=otel_metrics.get_meter_provider())
    event(logger, logging.INFO, "telemetry_started", endpoint_set=bool(os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")))
