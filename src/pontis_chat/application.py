import logging
import os
import time
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from pontis_chat.agent.service import get_chat_service
from pontis_chat.appconfig import AppConfig
from pontis_chat.backend.database import database_engine
from pontis_chat.backend.health import DatabaseHealth
from pontis_chat.dependency_injectors import initialize_app_config
from pontis_chat.middleware import BodyLimitMiddleware, SecurityHeadersMiddleware
from pontis_chat.observability import configure_logging, event, metrics
from pontis_chat.routes.chat import router as chat_router
from pontis_chat.routes.demo import router as demo_router
from pontis_chat.routes.report import router as report_router
from pontis_chat.routes.sessions import router as sessions_router
from pontis_chat.routes.site import router as site_router
from pontis_chat.routes.test_app import router as test_app_router

logger = logging.getLogger(__name__)


def _warm_up(app: FastAPI) -> None:
    """Do the slow first-request work at start-up, so the first visitor does not wait for it.

    Two things are slow the first time: opening the database connection, and loading and indexing
    the knowledge base. A failure here is logged and does not stop the service from starting; the
    first request then meets the same problem it would have met without a warm-up.
    """
    started = time.perf_counter()
    database_ready, _ = app.state.database_health.check()
    passages = None
    try:
        build = app.dependency_overrides.get(get_chat_service, get_chat_service)
        passages = len(build().kb.chunks)
    except Exception as error:  # noqa: BLE001  start anyway; the error type is enough to find it
        event(logger, logging.ERROR, "warm_up_failed", error=type(error).__name__)
    event(
        logger,
        logging.INFO,
        "warm_up_finished",
        database_ready=database_ready,
        passages=passages,
        seconds=time.perf_counter() - started,
    )


def create_app(
    config: AppConfig | None = None,
    *,
    env_file: str | Path = ".env",
    cors_origins: Sequence[str] = (),
    api_docs: bool = True,
    telemetry: bool = False,
    warm_up: bool = False,
    demo: bool = True,
) -> FastAPI:
    """Build an app, deferring environment loading until startup.

    ``cors_origins`` lists the origins of pages hosted elsewhere (for example a GitHub Pages site)
    that may call the API from a browser. The page the backend serves itself needs no entry.

    ``api_docs`` serves the interactive API pages and the schema (/docs, /redoc, /openapi.json).
    They are useful in development; a public deployment switches them off.

    ``telemetry`` exports metrics and application logs with OpenTelemetry. Off unless asked for.

    ``warm_up`` opens the database connection and loads the knowledge base during start-up.

    ``demo`` serves the presentation page's model demo (/demo): fixed questions about a fictional
    organization, with the safety layers off and on. It takes no text from the visitor.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        initialize_app_config(app, config, env_file=env_file)
        app.state.database_engine = database_engine(
            str(app.state.app_config.database_url)
        )
        app.state.database_health = DatabaseHealth(app.state.database_engine)
        metrics.watch_database(app.state.database_health.check)
        event(
            logger,
            logging.INFO,
            "application_started",
            guardrails=app.state.app_config.guardrails,
            telemetry=telemetry,
            api_docs=api_docs,
        )
        if warm_up:
            _warm_up(app)
        try:
            yield
        finally:
            event(logger, logging.INFO, "application_stopping")
            metrics.watch_database(None)
            app.state.database_engine.dispose()
            del app.state.database_health
            del app.state.database_engine
            del app.state.app_config

    application = FastAPI(
        title="Pontis Connect",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if api_docs else None,
        redoc_url="/redoc" if api_docs else None,
        openapi_url="/openapi.json" if api_docs else None,
    )
    # The middleware added last runs first. CORS stays outermost so a refused request still
    # carries the headers a browser on another origin needs in order to read the refusal.
    application.add_middleware(BodyLimitMiddleware)
    application.add_middleware(SecurityHeadersMiddleware)
    if cors_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=list(cors_origins),
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Content-Type", "Authorization"],
            expose_headers=["Retry-After"],
        )

    @application.exception_handler(SQLAlchemyError)
    async def database_unavailable(request, error):
        # Do not expose connection credentials, SQL parameters or user content.
        event(logger, logging.ERROR, "database_unavailable", error=type(error).__name__, path=request.url.path)
        return JSONResponse(
            status_code=503, content={"detail": "Database temporarily unavailable."}
        )

    application.include_router(test_app_router)
    application.include_router(chat_router)
    application.include_router(sessions_router)
    application.include_router(report_router)
    if demo:
        application.include_router(demo_router)
    application.include_router(site_router)
    if telemetry:
        from pontis_chat.observability.telemetry import start_telemetry

        start_telemetry(application)
    return application


def _switched_on(name: str, default: str) -> bool:
    return os.environ.get(name, default).strip().lower() not in {"false", "0", "no", "off", ""}


# Middleware, the docs routes and telemetry are fixed before startup, so these values are read from
# the process environment at import. Everything else is still loaded at startup.
configure_logging(os.environ.get("LOG_LEVEL", "INFO"))
app = create_app(
    cors_origins=[
        origin.strip()
        for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",")
        if origin.strip()
    ],
    api_docs=_switched_on("API_DOCS", "true"),
    telemetry=_switched_on("OTEL_ENABLED", "false"),
    warm_up=_switched_on("WARM_UP", "true"),
    demo=_switched_on("DEMO_ENDPOINT", "true"),
)
