from fastapi import FastAPI
from fastapi.testclient import TestClient

from pontis_chat.routes.chat.chat import ChatRequest
from pontis_chat.routes.report.report import PAGE
from pontis_chat.routes.site import router


def site() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_first_visit_is_optional_on_a_chat_request():
    assert ChatRequest(question="Hello").first_visit is None
    assert ChatRequest(question="Hello", first_visit=True).first_visit is True
    assert ChatRequest(question="Hello", first_visit=False).first_visit is False


def test_the_chat_asks_once_whether_this_is_a_first_visit():
    page = site().get("/").text
    script = site().get("/app.js").text

    assert 'id="chat-first-visit"' in page and "Is this your first time on this website?" in page
    assert page.count("data-first-visit=") == 2
    # The answer is kept in the browser and sent with each question; nothing identifies the visitor.
    assert "first_visit: firstVisitFlag()" in script
    assert "localStorage.setItem(firstVisitKey" in script


def test_a_skipped_first_visit_question_is_asked_again_before_the_first_message_is_sent():
    script = site().get("/app.js").text
    submit = script[script.index("async function submitChatMessage") :]

    # Asked under the visitor's message, outside the message list that re-renders by position.
    assert "chatMessages.after(firstVisitPrompt)" in script
    # The answer travels with the request, so the request waits for it; a retry is never held.
    asked, sent = submit.index("await askFirstVisit(controller)"), submit.index("await sendChatMessage(")
    assert asked < sent
    assert "if (retryIndex === null) {\n    await askFirstVisit(controller);" in submit
    # No answer never blocks the visitor: the wait ends on a timer, and on Refresh.
    assert "setTimeout(finish, firstVisitWaitMs)" in script
    assert "controller.signal.addEventListener('abort', finish)" in script


def test_the_report_page_has_a_first_time_visitors_section():
    page = PAGE.read_text(encoding="utf-8")

    assert "<h2>First-time visitors</h2>" in page and 'id="first-time"' in page
    assert "data.first_time" in page
