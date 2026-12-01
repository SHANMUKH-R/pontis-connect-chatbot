import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

from pontis_chat.routes.site import router


def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_home_page_and_its_assets_are_served():
    assert 'id="connect-chat"' in client().get("/").text
    assert client().get("/app.js").headers["content-type"].startswith("text/javascript")
    assert client().get("/styles.css").headers["content-type"].startswith("text/css")


def test_nothing_else_in_the_repository_root_is_served():
    for path in ("/.env", "/main.py", "/data/question_log.jsonl", "/README.md"):
        assert client().get(path).status_code == 404


def test_page_declares_where_its_chat_backend_is():
    declared = re.search(r'<meta name="chat-api-base" content="([^"]*)">', client().get("/").text)

    # Empty means "this page's own origin". Anything else must be a secure address with no trailing path.
    assert declared and re.fullmatch(r"(https://[a-z0-9.-]+)?", declared.group(1))


def test_a_local_copy_of_the_page_uses_the_backend_that_served_it():
    script = client().get("/app.js").text

    assert "servedLocally" in script and "'localhost'" in script


def test_answer_links_pass_the_same_check_as_sources_and_nothing_is_written_as_markup():
    script = client().get("/app.js").text

    assert script.count("trustedChatUrl(") == 3  # the check itself, sources, and links in an answer
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script


def test_the_chat_tells_members_what_happens_to_their_questions():
    page = client().get("/").text

    assert 'class="chat-notice"' in page and "are saved" in page and "AI model" in page
    assert "History stays in this browser tab" not in page


def test_content_policy_allows_the_chat_backend_and_nothing_inline():
    page = client().get("/").text
    policy = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]*)">', page).group(1)
    backend = re.search(r'<meta name="chat-api-base" content="([^"]*)">', page).group(1)
    rules = dict(rule.strip().split(" ", 1) for rule in policy.split(";"))

    assert rules["default-src"] == "'none'"
    assert not backend or backend in rules["connect-src"].split()
    assert "unsafe" not in policy and "*" not in policy
