"""The /chat route gives the service the member's own words and stores only redacted text.

These tests use a stand-in for the database, so they run without Postgres.
"""

import json
from contextlib import nullcontext
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from pontis_chat.agent.service import ChatService, ChatSettings, get_chat_service
from pontis_chat.backend.database import get_db
from pontis_chat.backend.limits import enforce_limits
from pontis_chat.backend.service import PersistentChatService
from pontis_chat.routes.chat import router

EMAIL = "pat@example.org"
QUESTION = f"My email is {EMAIL}. Is there a recycling program?"


class FakeDatabase:
    """Records the parameters of each statement instead of running it."""

    def __init__(self):
        self.rows = []

    def begin(self):
        return nullcontext()

    def execute(self, statement, parameters=None):
        self.rows.append(parameters or {})


def make_settings(tmp_path, **overrides):
    return ChatSettings(
        _env_file=None, question_log_path=str(tmp_path / "log.jsonl"), **overrides
    )


def post_chat(kb, settings, db):
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_chat_service] = lambda: ChatService(
        kb, settings, client=None
    )
    app.dependency_overrides[enforce_limits] = lambda: None
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app).post("/chat", json={"question": QUESTION, "history": []})


def test_chat_reports_the_redaction_and_stores_no_personal_data(kb, tmp_path):
    db = FakeDatabase()

    response = post_chat(kb, make_settings(tmp_path), db)

    assert "pii_redacted:email" in response.json()["flags"]
    assert EMAIL not in db.rows[0]["question"]


def test_with_guardrails_off_the_service_gets_the_question_unchanged(
    kb, tmp_path, monkeypatch
):
    received = []
    original = ChatService._retrieval_only_reply

    def capture(self, ctx, query, history):
        received.append(query)
        return original(self, ctx, query, history)

    monkeypatch.setattr(ChatService, "_retrieval_only_reply", capture)
    db = FakeDatabase()

    post_chat(kb, make_settings(tmp_path, guardrails=False), db)

    # The guardrails-off arm of the evaluation must see what a member typed, or it measures nothing.
    assert EMAIL in received[0]
    # What is stored is redacted in both arms.
    assert EMAIL not in db.rows[0]["question"]


@pytest.mark.parametrize("log_evidence", [True, False])
def test_evidence_file_is_written_only_when_asked_for(kb, tmp_path, log_evidence):
    settings = make_settings(tmp_path, log_evidence=log_evidence)
    db = FakeDatabase()

    PersistentChatService(ChatService(kb, settings), db).answer(
        "Is there a recycling program?"
    )

    log = Path(settings.question_log_path)
    assert len(db.rows) == 1
    assert log.exists() is log_evidence
    if log_evidence:
        record = json.loads(log.read_text())
        assert record["answer"] and "evidence" in record
