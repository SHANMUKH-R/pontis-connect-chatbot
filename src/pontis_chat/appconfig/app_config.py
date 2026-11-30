from typing import Any, cast

from fastapi import Request
from pydantic import Field, PostgresDsn, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class AppConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )

    app_name: str = Field(default="Pontis Connect", min_length=1)
    database_url: PostgresDsn = Field(repr=False)
    requests_per_minute: int = Field(default=19, ge=1)
    daily_request_cap: int = Field(default=1000, ge=1)
    # Name of the request header in which a hosting proxy reports the visitor's address, for
    # example CF-Connecting-IP. Set it only behind a proxy that overwrites the header on every
    # request; otherwise a caller could put anything in it. Empty means the connecting address.
    client_ip_header: str = Field(default="", max_length=64)
    # Daily cap for one visitor, so one address cannot use up the shared daily cap. It applies
    # only when the address came from client_ip_header.
    daily_requests_per_visitor: int = Field(default=300, ge=1)
    session_history_limit: int = Field(default=20, ge=1, le=20)
    # Staff password for the "what members ask" report. The report is switched off while this is unset.
    report_token: SecretStr | None = Field(default=None, min_length=16, repr=False)
    guardrails: bool = True
    health_status: str = Field(default="Ok", min_length=1)

    def __init__(self, **values: Any) -> None:
        """Allow required fields to come from BaseSettings' environment sources."""
        # An explicit constructor keeps type checkers from requiring env-backed
        # fields as arguments. BaseSettings still validates every field at runtime.
        super().__init__(**values)


def get_app_config(request: Request) -> AppConfig:
    """Return the configuration validated during this app's startup."""
    return cast(AppConfig, request.app.state.app_config)
