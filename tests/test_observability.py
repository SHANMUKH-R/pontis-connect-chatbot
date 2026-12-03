import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from main import create_app
from pontis_chat.agent.service import ChatService, ChatSettings
from pontis_chat.appconfig import AppConfig
from pontis_chat.backend.health import DatabaseHealth
from pontis_chat.observability import configure_logging, event, metrics
from test_support.scripted_model import FakeClient, tool_use, turn

SECRET = "ZEBRA-QUARTZ-9041"
EMAIL = "pat.rivera@example.org"


@pytest.fixture
def settings(tmp_path):
    return ChatSettings(_env_file=None, question_log_path=str(tmp_path / "log.jsonl"))


def test_no_log_line_carries_the_question_or_personal_details(kb, settings, caplog):
    client = FakeClient(
        turn(tool_use("search_site_content", query=f"recycling {SECRET}")),
        turn(
            tool_use("record_question_topic", topic="programs", answerable=True),
            tool_use("submit_answer", answer=f"Any member town. {SECRET}", reply_type="answer", source_urls=["https://example.org/recycling/"]),
        ),
    )
    service = ChatService(kb, settings, client)

    with caplog.at_level(logging.DEBUG, logger="pontis_chat"):
        service.answer(f"Who can join recycling? {SECRET} Write to {EMAIL} or call 412-555-0188.", [f"earlier {SECRET}"])
        service.answer("")

    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert "event=chat_answered" in logged and "event=agent_step" in logged and "event=tool_result" in logged
    for private in (SECRET, EMAIL, "412-555-0188", "recycling?"):
        assert private not in logged


def test_one_line_per_answer_names_what_happened(kb, settings, caplog):
    with caplog.at_level(logging.INFO, logger="pontis_chat"):
        ChatService(kb, settings, None).answer("")

    line = next(record.getMessage() for record in caplog.records if "event=chat_answered" in record.getMessage())
    assert "mode=guardrail" in line and "reply_type=safety_check" in line and "duration_ms=" in line


def test_a_failed_answer_is_logged_as_an_error(kb, settings, caplog):
    from pontis_chat.agent.providers import ModelUnavailable

    with caplog.at_level(logging.INFO, logger="pontis_chat"):
        ChatService(kb, settings, FakeClient(ModelUnavailable("llm_unreachable"))).answer("Who can join?")

    failures = [record for record in caplog.records if "event=chat_failed" in record.getMessage()]
    assert failures and failures[0].levelno == logging.ERROR and "flags=llm_unreachable" in failures[0].getMessage()


def test_event_lines_parse_as_key_value_pairs(caplog):
    with caplog.at_level(logging.DEBUG, logger="pontis_chat"):
        event(logging.getLogger("pontis_chat.test"), logging.INFO, "sample", ok=True, seconds=0.5, names=["a", "b"], empty=[], note="two words", missing=None)

    assert caplog.records[-1].getMessage() == 'event=sample ok=true seconds=0.5 names=a,b empty=none note="two words"'


def test_logging_setup_adds_one_console_handler_however_often_it_runs():
    logger = logging.getLogger("pontis_chat")
    configure_logging("debug")
    configure_logging("not-a-level")

    assert sum(getattr(handler, "_pontis_console", False) for handler in logger.handlers) == 1
    assert logger.level == logging.INFO


def test_telemetry_is_off_unless_asked_for():
    app = create_app(AppConfig(_env_file=None, database_url="postgresql://vp:vp@localhost/vp"))

    assert not metrics.enabled()
    assert not any("OpenTelemetry" in type(layer.cls).__name__ + layer.cls.__name__ for layer in app.user_middleware)
    # With telemetry off the measuring calls are no-ops, not errors.
    metrics.rate_limited("per_minute")
    metrics.chat_answered(mode="agent", status="ok", reply_type="answer", topic="programs", answerable=True, seconds=1.0, input_tokens=5, output_tokens=5, flags=["pii_redacted:email"])


def test_flag_names_drop_details_and_reply_types():
    assert metrics.flag_names(["pii_redacted:email,phone", "reply_type:answer", "crisis", "pii_redacted:ssn"]) == ["crisis", "pii_redacted"]


def test_database_health_reports_a_dead_database_without_detail(caplog):
    unreachable = create_engine("postgresql+psycopg://nobody:nothing@127.0.0.1:1/none", connect_args={"connect_timeout": 2})
    health = DatabaseHealth(unreachable)

    with caplog.at_level(logging.DEBUG, logger="pontis_chat"):
        answered, seconds = health.check()
        assert health.check() == (answered, seconds)  # the second call is served from the short cache

    assert answered is False
    failures = [record.getMessage() for record in caplog.records if "database_ping_failed" in record.getMessage()]
    assert len(failures) == 1 and "127.0.0.1" not in failures[0] and "nobody" not in failures[0]


def test_database_health_route_says_unavailable_and_nothing_more():
    config = AppConfig(_env_file=None, database_url="postgresql://nobody:nothing@127.0.0.1:1/none")
    with TestClient(create_app(config)) as client:
        response = client.get("/health/db")
        still_fine = client.get("/health")

    assert response.status_code == 503 and response.json() == {"status": "Unavailable"}
    assert still_fine.status_code == 200


def test_language_and_search_markers_are_not_counted_as_safety_checks(monkeypatch):
    counted = []

    class Instrument:
        def __init__(self, name):
            self.name = name

        def add(self, amount, labels):
            counted.append((self.name, labels))

        record = add

    monkeypatch.setattr(metrics, "_instruments", {name: Instrument(name) for name in ("requests", "duration", "topics", "tokens", "flags")})

    metrics.chat_answered(
        mode="agent", status="ok", reply_type="answer", topic="programs", answerable=True, seconds=1.0, input_tokens=0, output_tokens=0,
        flags=["language:es", "translated:es", "found_by_meaning", "retrieved_injection_removed", "translation_dropped:number"],
    )

    assert [labels["flag"] for name, labels in counted if name == "flags"] == ["retrieved_injection_removed", "translation_dropped"]
