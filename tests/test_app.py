import logging
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from main import create_app
from pontis_chat.agent.service import get_chat_service
from pontis_chat.appconfig import AppConfig
from pontis_chat.dependency_injectors import AppConfigDep
from pontis_chat.middleware import MAX_BODY_BYTES
from pontis_chat.routes.chat.chat import ChatRequest


def test_startup_loads_settings_and_routes_can_access_them(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("HEALTH_STATUS", raising=False)
    env_file = tmp_path / ".env"
    app = create_app(env_file=env_file)
    assert not hasattr(app.state, "app_config")
    # Create the file after app construction to verify deferred loading.
    env_file.write_text(
        "DATABASE_URL=postgresql://vp:vp@localhost:5432/vp\nHEALTH_STATUS=Configured health\n"
    )

    @app.get("/test-settings")
    def read_settings(settings: AppConfigDep):
        assert settings is app.state.app_config
        return {"app_name": settings.app_name}

    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "Configured health"}
        response = client.get("/test-settings")
        assert response.status_code == 200
        assert response.json() == {"app_name": app.state.app_config.app_name}
        assert client.get("/openapi.json").status_code == 200

    assert not hasattr(app.state, "app_config")


def test_invalid_configuration_prevents_startup(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "invalid")
    app = create_app(env_file=tmp_path / "missing.env")
    with pytest.raises(ValidationError), TestClient(app):
        pass


def test_apps_have_independent_settings():
    first = AppConfig(
        _env_file=None,
        database_url="postgresql://vp:vp@localhost/vp",
        app_name="A",
        health_status="Ok",
    )
    second = AppConfig(
        _env_file=None,
        database_url="postgresql://vp:vp@localhost/vp",
        app_name="B",
        health_status="Second app",
    )
    with TestClient(create_app(first)) as a, TestClient(create_app(second)) as b:
        assert a.app.state.app_config is first
        assert b.app.state.app_config is second
        assert a.get("/health").json() == {"status": "Ok"}
        assert b.get("/health").json() == {"status": "Second app"}


CONFIG = {"_env_file": None, "database_url": "postgresql://vp:vp@localhost/vp"}


def test_api_documentation_can_be_switched_off_for_a_public_deployment():
    with TestClient(create_app(AppConfig(**CONFIG), api_docs=False)) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404
        assert client.get("/health").status_code == 200


def test_every_response_carries_the_security_headers():
    with TestClient(create_app(AppConfig(**CONFIG))) as client:
        for path in ("/health", "/", "/no-such-page"):
            headers = client.get(path).headers
            assert headers["x-content-type-options"] == "nosniff"
            assert headers["x-frame-options"] == "DENY"
            assert headers["referrer-policy"] == "strict-origin-when-cross-origin"


def test_an_oversized_request_is_refused_before_it_is_parsed():
    oversized = b'{"question": "' + b"a" * MAX_BODY_BYTES + b'"}'
    origin = "https://pages.example"
    with TestClient(create_app(AppConfig(**CONFIG), cors_origins=[origin])) as client:
        declared = client.post("/chat", content=oversized, headers={"Content-Type": "application/json", "Origin": origin})
        streamed = client.post(
            "/chat",
            content=(oversized[start : start + 8192] for start in range(0, len(oversized), 8192)),
            headers={"Content-Type": "application/json"},
        )

    assert declared.status_code == 413 and streamed.status_code == 413
    assert declared.json() == {"detail": "Request body too large."}
    # A page on another origin can only read the refusal if it carries the CORS header.
    assert declared.headers["access-control-allow-origin"] == origin


def test_chat_request_caps_each_field_above_what_the_page_can_send():
    ChatRequest(question="q" * 2000, history=["h" * 2000] * 20)

    for too_large in ({"question": "q" * 4001}, {"history": ["h" * 2001]}, {"history": ["h"] * 21}):
        with pytest.raises(ValidationError):
            ChatRequest(**too_large)


def test_warm_up_loads_the_knowledge_base_before_the_first_request(caplog):
    built = []

    def fake_service():
        built.append(1)
        return SimpleNamespace(kb=SimpleNamespace(chunks=[1, 2, 3]))

    # An unreachable database: the warm-up reports it and the service still starts.
    config = AppConfig(_env_file=None, database_url="postgresql://nobody:nothing@127.0.0.1:1/none")
    app = create_app(config, warm_up=True)
    app.dependency_overrides[get_chat_service] = fake_service

    with caplog.at_level(logging.INFO, logger="pontis_chat"), TestClient(app) as client:
        assert built == [1]
        assert client.get("/health").status_code == 200

    line = next(record.getMessage() for record in caplog.records if "event=warm_up_finished" in record.getMessage())
    assert "database_ready=false" in line and "passages=3" in line


def test_a_failed_warm_up_does_not_stop_the_service(caplog):
    def broken_service():
        raise FileNotFoundError("no knowledge base here")

    app = create_app(AppConfig(**CONFIG), warm_up=True)
    app.dependency_overrides[get_chat_service] = broken_service

    with caplog.at_level(logging.INFO, logger="pontis_chat"), TestClient(app) as client:
        assert client.get("/health").status_code == 200

    assert any("event=warm_up_failed error=FileNotFoundError" in record.getMessage() for record in caplog.records)


def test_no_warm_up_unless_asked_for():
    built = []
    app = create_app(AppConfig(**CONFIG))
    app.dependency_overrides[get_chat_service] = lambda: built.append(1)

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

    assert built == []
