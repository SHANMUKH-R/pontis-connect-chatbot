# Monitoring

Metrics and logs for the chatbot backend, shown on two Grafana dashboards.

```
app  --OTLP-->  OpenTelemetry Collector  -->  Prometheus (metrics)  --+
                                         -->  Loki (logs)  -----------+-->  Grafana
```

It is **off by default**. The app exports nothing unless it is started with `OTEL_ENABLED=true`, so
a deployment that does not ask for monitoring behaves exactly as before.

| Health and performance | Logs |
|---|---|
| ![Metrics dashboard](../docs/images/monitoring-metrics.png) | ![Logs dashboard](../docs/images/monitoring-logs.png) |

Both screenshots are from a local run on a fictional test website with a small local model.

## Files

| File | What it is |
|---|---|
| `docker-compose.yaml` | Starts the four services below on this computer only |
| `otel-collector.yaml` | The collector: receives what the app sends, passes metrics to Prometheus and logs to Loki |
| `prometheus.yaml` | Prometheus: reads the metrics from the collector every 15 seconds |
| `grafana/provisioning/datasources/datasources.yaml` | Tells Grafana where Prometheus and Loki are |
| `grafana/provisioning/dashboards/dashboards.yaml` | Tells Grafana to load the dashboards in `grafana/dashboards/` |
| `grafana/dashboards/pontis-metrics.json` | Dashboard 1: health and performance (Prometheus) |
| `grafana/dashboards/pontis-logs.json` | Dashboard 2: logs by level (Loki) |
| `grafana/hosted/*.json` | The same two dashboards in import format, for a Grafana that is not this local one |
| `grafana/build_dashboards.py` | Regenerates the dashboard files (add `--for-import` for the hosted copies). Edit this, not the JSON |

In the app: `src/pontis_chat/observability/` (logging, metrics, export) and
`src/pontis_chat/backend/health.py` (the database check behind `/health/db`).

## Run it locally

```sh
docker compose -f monitoring/docker-compose.yaml up -d

OTEL_ENABLED=true OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 \
  uv run uvicorn main:app --port 8010
```

Open http://127.0.0.1:3000. No sign-in is needed to view. Ask the chat a few questions and the
panels fill in within about 30 seconds.

Stop it with `docker compose -f monitoring/docker-compose.yaml down`.

## Monitor the hosted backend (Grafana Cloud)

The local stack only sees an app running on the same computer. To watch the hosted backend, the app
sends the same metrics and logs straight to a hosted Grafana stack. The free plan is enough.

```
hosted app  --OTLP-->  Grafana Cloud gateway  -->  hosted Prometheus and Loki  -->  hosted Grafana
```

1. **Get the connection values.** In the Grafana Cloud portal open the stack, choose
   **OpenTelemetry**, then **Configure**, and create a token. The page shows an endpoint and a
   headers value.
2. **Set them on the host** (on Render: the service's **Environment** page), then let it redeploy:

   | Variable | Value |
   |---|---|
   | `OTEL_ENABLED` | `true` |
   | `OTEL_EXPORTER_OTLP_ENDPOINT` | the endpoint from step 1, ending in `/otlp` |
   | `OTEL_EXPORTER_OTLP_HEADERS` | the headers value from step 1, starting `Authorization=Basic`. A secret |

   The app logs `event=telemetry_started endpoint_set=true` when it starts.

   Paste the headers value on one line with **no quotation marks around it**. If the value is
   malformed, the OpenTelemetry library rejects it and prints it, token included, in the host's
   log. If that happens, revoke the token in Grafana Cloud and create a new one.
3. **Import the dashboards.** In the hosted Grafana: **Dashboards**, **New**, **Import**, upload
   `grafana/hosted/pontis-metrics.json` and pick the stack's Prometheus data source. Do the same
   with `grafana/hosted/pontis-logs.json` and its Loki data source.

To switch it off, set `OTEL_ENABLED=false`. A wrong endpoint or token does not affect visitors: the
app starts and answers as usual and only logs that the export failed.

What leaves the host is what the two sections below describe, and nothing else: counts, durations
and the application's own log lines. Without the local collector in between, each exported log line
also carries the name of the source file and line that wrote it.

## Settings

All read from the process environment, not from `.env`, because they take effect before the app
loads its settings.

| Variable | Default | Meaning |
|---|---|---|
| `LOG_LEVEL` | `INFO` | `DEBUG` adds a line for every agent step and tool call. `ERROR` keeps only failures |
| `OTEL_ENABLED` | `false` | `true` exports metrics and application logs |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://localhost:4318` | Where to send them: the local collector, or a hosted OTLP gateway |
| `OTEL_EXPORTER_OTLP_HEADERS` | unset | Credentials for a hosted gateway. A secret: set it in the host's settings, never in a file |
| `OTEL_SERVICE_NAME` | `pontis-chat` | The name the dashboards filter on |

## What is logged, and what never is

Every line is `event=<name> key=value ...`. Levels:

- **ERROR**: an answer failed (`chat_failed`), the database did not answer (`database_ping_failed`, `database_unavailable`).
- **WARNING**: a request was refused by a limit (`request_refused`), the staff report was refused (`report_refused`), the model was unreachable.
- **INFO**: one line per answered question (`chat_answered`), start and stop, the report being served.
- **DEBUG**: each agent step and tool call (`agent_step`, `tool_result`), each database ping.

No log line, at any level, contains the member's question, earlier questions, the answer, a search
query, tool input or output, a token, or a visitor address. Lines carry names, counts, flags and
durations only. `tests/test_observability.py` checks this.

Only the application's own log lines are exported. The web server's access log, which includes
visitor addresses, stays on the console.

## What is measured

| Metric | Meaning |
|---|---|
| `pontis_app_up` | 1 while the app is running and reporting |
| `pontis_db_up`, `pontis_db_ping_duration_seconds` | Whether the database answered the last ping, and how long it took |
| `pontis_chat_requests_total` | Questions, by mode, status, reply type, and whether the website could answer |
| `pontis_chat_duration_seconds` | Time to answer one question |
| `pontis_chat_topics_total`, `pontis_chat_flags_total` | Questions by topic; safety checks that fired |
| `pontis_chat_tokens_total` | Model tokens, input and output |
| `pontis_requests_rate_limited_total` | Requests refused, by which limit |
| `pontis_kb_passages` | Passages in the search index |
| `http_server_duration_milliseconds` | Response time for every address, from the FastAPI instrumentation |

`GET /health/db` returns `{"status": "Ok"}` or 503 `{"status": "Unavailable"}`. It checks the
database at most once every 15 seconds and never returns error detail. `GET /health` is unchanged.

## Limits

- The app pushes its metrics. When it is stopped or asleep nothing arrives, and the "Application"
  panel shows "Not reporting" about a minute later (about two minutes on a hosted stack). A sleeping
  free-tier host looks the same as a crash.
- Totals on the dashboard count from when the app last started.
- The hosted dashboards are private to the Grafana account that holds them.
