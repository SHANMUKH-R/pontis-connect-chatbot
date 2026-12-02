"""Writes the two Grafana dashboards as JSON.

Usage: build_dashboards.py <output folder> [levels] [--for-import]

Without the flag the dashboards are for the local stack in this folder, which names its data
sources "prometheus" and "loki". With --for-import they are for any other Grafana, such as
Grafana Cloud: the import screen asks which Prometheus and Loki data source to use.
"""
import json
import sys
from pathlib import Path

FOR_IMPORT = "--for-import" in sys.argv
args = [a for a in sys.argv[1:] if not a.startswith("--")]
out = Path(args[0])
PROM = {"type": "prometheus", "uid": "${DS_PROMETHEUS}" if FOR_IMPORT else "prometheus"}
LOKI = {"type": "loki", "uid": "${DS_LOKI}" if FOR_IMPORT else "loki"}
# The local collector forgets a stopped app after a minute. A hosted store keeps showing the last
# value for five, so there the "is it up" panels look only at the last two minutes.
latest = (lambda metric: f"last_over_time({metric}[2m])") if FOR_IMPORT else (lambda metric: metric)
GOES_QUIET = "about two minutes" if FOR_IMPORT else "about a minute"
SERVICE = '{service_name="pontis-chat"}'
_id = 0


def panel(kind, title, x, y, w, h, targets, datasource, description="", **extra):
    global _id
    _id += 1
    base = {
        "id": _id, "type": kind, "title": title, "description": description, "datasource": datasource,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [{"refId": chr(65 + i), "datasource": datasource, **t} for i, t in enumerate(targets)],
        "fieldConfig": {"defaults": {}, "overrides": []}, "options": {},
    }
    for key, value in extra.items():
        if key in ("defaults", "overrides"):
            base["fieldConfig"][key] = value
        else:
            base[key] = value
    return base


def prom(expr, legend="", instant=False):
    return {"expr": expr, "legendFormat": legend, "instant": instant, "range": not instant}


def loki(expr, legend="", instant=False):
    return {"expr": expr, "legendFormat": legend, "queryType": "instant" if instant else "range"}


def stat(title, x, y, w, expr, description="", unit="none", mappings=None, thresholds=None, no_value=None, decimals=None):
    defaults = {"unit": unit, "mappings": mappings or [], "thresholds": thresholds or {"mode": "absolute", "steps": [{"color": "text", "value": None}]}}
    if no_value:
        defaults["noValue"] = no_value
    if decimals is not None:
        defaults["decimals"] = decimals
    return panel("stat", title, x, y, w, 4, [prom(expr, instant=True)], PROM, description, defaults=defaults,
                 options={"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "value", "graphMode": "none", "textMode": "auto"})


def series(title, x, y, w, h, targets, description="", unit="none", stacked=False, datasource=PROM, step=False, overrides=None):
    custom = {"lineWidth": 2, "fillOpacity": 10, "showPoints": "auto", "spanNulls": False}
    if stacked:
        custom.update({"stacking": {"mode": "normal"}, "drawStyle": "bars", "fillOpacity": 70, "lineWidth": 0})
    if step:
        custom["lineInterpolation"] = "stepAfter"
    return panel("timeseries", title, x, y, w, h, targets, datasource, description, defaults={"unit": unit, "custom": custom, "min": 0}, overrides=overrides or [],
                 options={"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}})


def bars(title, x, y, w, h, expr, legend, description=""):
    return panel("bargauge", title, x, y, w, h, [prom(expr, legend, instant=True)], PROM, description,
                 defaults={"unit": "none", "min": 0, "thresholds": {"mode": "absolute", "steps": [{"color": "blue", "value": None}]}},
                 options={"orientation": "horizontal", "displayMode": "basic", "reduceOptions": {"calcs": ["lastNotNull"]}, "showUnfilled": True, "valueMode": "text"})


def logs(title, x, y, w, h, expr, description=""):
    return panel("logs", title, x, y, w, h, [loki(expr)], LOKI, description,
                 options={"showTime": True, "wrapLogMessage": True, "sortOrder": "Descending", "enableLogDetails": True, "dedupStrategy": "none", "prettifyLogMessage": False})


def dashboard(uid, title, description, panels, variables=()):
    inputs = {"__inputs": [
        {"name": "DS_PROMETHEUS", "label": "Prometheus (metrics)", "type": "datasource", "pluginId": "prometheus", "pluginName": "Prometheus", "description": "Where the app's metrics are stored."},
        {"name": "DS_LOKI", "label": "Loki (logs)", "type": "datasource", "pluginId": "loki", "pluginName": "Loki", "description": "Where the app's logs are stored."},
    ]} if FOR_IMPORT else {}
    if inputs:  # Ask only for the data source this dashboard uses.
        inputs["__inputs"] = [i for i in inputs["__inputs"] if f"${{{i['name']}}}" in json.dumps(panels)]
    return {
        **inputs,
        "uid": uid, "title": title, "description": description, "tags": ["pontis"], "timezone": "browser", "editable": True,
        "schemaVersion": 39, "version": 1, "refresh": "15s", "time": {"from": "now-30m", "to": "now"},
        "templating": {"list": list(variables)}, "annotations": {"list": []}, "panels": panels, "links": [
            {"title": "Health and performance", "type": "link", "url": "/d/pontis-metrics", "keepTime": True},
            {"title": "Logs", "type": "link", "url": "/d/pontis-logs", "keepTime": True},
        ],
    }


since_start = "Counted since the app last started. The count begins again after a restart or a redeploy."
total = lambda metric, by: f"sum by ({by}) (last_over_time({metric}[$__range]))"
GREEN_RED = {"mode": "absolute", "steps": [{"color": "red", "value": None}, {"color": "green", "value": 1}]}

metrics = [
    stat("Application", 0, 0, 4, f"max({latest('pontis_app_up')})", f"Whether the app is running and sending measurements. The app reports about every 15 seconds; it shows as not reporting {GOES_QUIET} after it stops or goes to sleep.",
         mappings=[{"type": "value", "options": {"1": {"text": "Running", "color": "green"}}}], thresholds=GREEN_RED, no_value="Not reporting"),
    stat("Database", 4, 0, 4, f"min({latest('pontis_db_up')})", "Whether the database answered the app's last ping. Checked about every 15 seconds.",
         mappings=[{"type": "value", "options": {"1": {"text": "Healthy", "color": "green"}, "0": {"text": "Not answering", "color": "red"}}}], thresholds=GREEN_RED, no_value="Unknown"),
    stat("Database ping", 8, 0, 4, f"max({latest('pontis_db_ping_duration_seconds')})", "How long the last database ping took.", unit="s", decimals=3,
         thresholds={"mode": "absolute", "steps": [{"color": "green", "value": None}, {"color": "yellow", "value": 0.25}, {"color": "red", "value": 1}]}),
    stat("Questions answered", 12, 0, 4, "sum(last_over_time(pontis_chat_requests_total[$__range]))", since_start, no_value="0"),
    stat("Typical answer time", 16, 0, 4, "histogram_quantile(0.5, sum by (le) (last_over_time(pontis_chat_duration_seconds_bucket[$__range])))", "Median time to answer one question. " + since_start, unit="s", decimals=1),
    stat("Passages indexed", 20, 0, 4, f"max({latest('pontis_kb_passages')})", "How much website content the assistant can search."),

    series("Time to answer a question", 0, 4, 12, 8, [
        prom("histogram_quantile(0.5, sum by (le) (rate(pontis_chat_duration_seconds_bucket[5m])))", "typical (median)"),
        prom("histogram_quantile(0.95, sum by (le) (rate(pontis_chat_duration_seconds_bucket[5m])))", "slow (95th percentile)"),
    ], "From the question arriving to the answer leaving, including the model and every search.", unit="s"),
    series("Response time by address", 12, 4, 12, 8, [
        prom("histogram_quantile(0.95, sum by (le, http_target) (rate(http_server_duration_milliseconds_bucket[5m])))", "{{http_target}}"),
    ], "95th percentile response time for each address the backend serves: the page, the chat, the health checks. This measure tops out at 10 seconds; use the panel on the left for long answers.", unit="ms"),

    series("Questions per minute, by outcome", 0, 12, 12, 7, [
        prom("sum by (status) (rate(pontis_chat_requests_total[5m])) * 60", "{{status}}"),
    ], "ok: answered. unavailable: declined, redirected, or not found on the website. error: the model or the app failed.", stacked=True,
        overrides=[{"matcher": {"id": "byName", "options": name}, "properties": [{"id": "color", "value": {"mode": "fixed", "fixedColor": color}}]}
                   for name, color in (("ok", "green"), ("unavailable", "yellow"), ("error", "red"))]),
    series("Requests per minute, by address and result", 12, 12, 12, 7, [
        prom("sum by (http_target, http_status_code) (rate(http_server_duration_milliseconds_count[5m])) * 60", "{{http_target}} {{http_status_code}}"),
    ], "Every request to the backend. 429 is a refused request; 5xx is a failure.", stacked=True),

    series("Database health over time", 0, 19, 12, 6, [prom(f"min({latest('pontis_db_up')})", "database answering (1 = yes, 0 = no)")],
           "Drops to 0 while the database does not answer.", step=True),
    series("Database ping time", 12, 19, 12, 6, [prom(f"max({latest('pontis_db_ping_duration_seconds')})", "ping")], "A rising ping time is an early sign of database trouble.", unit="s"),

    bars("Kinds of reply", 0, 25, 8, 8, total("pontis_chat_requests_total", "reply_type"), "{{reply_type}}", since_start),
    bars("Could the website answer?", 8, 25, 8, 8, total("pontis_chat_requests_total", "answerable"), "{{answerable}}", "The assistant's own judgement for each question. 'no' is the list of gaps for staff. " + since_start),
    bars("Topics asked about", 16, 25, 8, 8, total("pontis_chat_topics_total", "topic"), "{{topic}}", since_start),

    bars("Safety checks that fired", 0, 33, 8, 8, total("pontis_chat_flags_total", "flag"), "{{flag}}", "Each time a code check acted: personal data removed, a crisis reply, a planted instruction stripped, and so on. " + since_start),
    bars("Requests refused by a limit", 8, 33, 8, 8, total("pontis_requests_rate_limited_total", "limit"), "{{limit}}", "per_minute, visitor_daily or daily. " + since_start),
    bars("Model tokens used", 16, 33, 8, 4, total("pontis_chat_tokens_total", "direction"), "{{direction}}", since_start),
    stat("Estimated model cost", 16, 37, 8, '(sum(last_over_time(pontis_chat_tokens_total{direction="input"}[$__range])) * 0.10 + sum(last_over_time(pontis_chat_tokens_total{direction="output"}[$__range])) * 0.50) / 1e6',
         "Tokens priced at Claude Haiku 5.5 list price ($0.10 in, $0.50 out per million). An estimate, and meaningless when a local model is in use. " + since_start, unit="currencyUSD", decimals=4, no_value="$0"),
]

level_variable = {
    "name": "level", "label": "Level", "type": "custom", "multi": True, "includeAll": True, "allValue": ".+",
    "query": "LEVELS", "current": {"text": "All", "value": "$__all"}, "options": [],
}
search_variable = {"name": "search", "label": "Contains", "type": "textbox", "query": "", "current": {"text": "", "value": ""}}
count = lambda extra: f"sum(count_over_time({SERVICE} {extra} [$__range]))"


def count_stat(title, x, expr, description, color):
    return panel("stat", title, x, 0, 6, 4, [loki(expr, instant=True)], LOKI, description,
                 defaults={"unit": "none", "noValue": "0", "thresholds": {"mode": "absolute", "steps": [{"color": "text", "value": None}, {"color": color, "value": 1}]}},
                 options={"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "value", "graphMode": "none"})


log_panels = [
    count_stat("Errors", 0, count('| detected_level="error"'), "Lines logged at error level in the selected time range.", "red"),
    count_stat("Failed answers", 6, count('|= "event=chat_failed"'), "Questions the assistant could not answer because the model or the app failed.", "red"),
    count_stat("Requests refused by a limit", 12, count('|= "event=request_refused"'), "Requests turned away by the per-minute or daily limits.", "orange"),
    count_stat("Questions answered", 18, count('|= "event=chat_answered"'), "One info line is written for every answered question.", "green"),
    series("Log lines by level", 0, 4, 24, 7, [loki(f"sum by (detected_level) (count_over_time({SERVICE} [$__auto]))", "{{detected_level}}")],
           "How much the app is logging at each level. Debug lines appear only when the app runs with LOG_LEVEL=DEBUG.", stacked=True, datasource=LOKI),
    logs("Errors and warnings", 0, 11, 24, 8, f'{SERVICE} | detected_level=~"error|warn"', "Start here when something looks wrong."),
    logs("One line per answered question", 0, 19, 24, 9, f'{SERVICE} |~ "event=chat_(answered|failed)"',
         "Mode, outcome, reply type, topic, time taken and which safety checks fired. Never the question or the answer."),
    logs("Slow answers (over 10 seconds)", 0, 28, 12, 8, f'{SERVICE} |= "event=chat_answered" | logfmt | duration_ms > 10000 | line_format "{{{{.duration_ms}}}} ms  topic={{{{.topic}}}} mode={{{{.mode}}}} reply_type={{{{.reply_type}}}} passages_shown={{{{.passages_shown}}}} output_tokens={{{{.output_tokens}}}}"', "Answers that kept a member waiting."),
    logs("How the agent worked (debug)", 12, 28, 12, 8, f'{SERVICE} |~ "event=(agent_step|tool_result)"', "Each step the model took and each tool it called, with sizes only. Needs LOG_LEVEL=DEBUG."),
    logs("All log lines (use the Level and Contains boxes above)", 0, 36, 24, 12, f'{SERVICE} | detected_level=~"$level" |= `$search`', "Everything the app logged, filtered by the two boxes at the top."),
]

out.mkdir(parents=True, exist_ok=True)
levels = args[1] if len(args) > 1 else "debug,info,warn,error"
level_variable["query"] = levels
level_variable["options"] = [{"text": "All", "value": "$__all", "selected": True}] + [{"text": v, "value": v, "selected": False} for v in levels.split(",")]
(out / "pontis-metrics.json").write_text(json.dumps(dashboard("pontis-metrics", "Pontis chatbot: health and performance", "Is the assistant up, is the database healthy, how fast are answers, and what is it being asked. Source: Prometheus.", metrics), indent=2) + "\n")
(out / "pontis-logs.json").write_text(json.dumps(dashboard("pontis-logs", "Pontis chatbot: logs", "What the app logged, by level. Source: Loki.", log_panels, [level_variable, search_variable]), indent=2) + "\n")
print("wrote", [p.name for p in sorted(out.glob("*.json"))], "| metric panels:", len(metrics), "| log panels:", len(log_panels))
