import os
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from pontis_chat.appconfig import AppConfig
from pontis_chat.backend.database import database_engine
from pontis_chat.dependency_injectors import initialize_app_config
from pontis_chat.middleware import BodyLimitMiddleware, SecurityHeadersMiddleware
from pontis_chat.routes.chat import router as chat_router
from pontis_chat.routes.report import router as report_router
from pontis_chat.routes.sessions import router as sessions_router
from pontis_chat.routes.site import router as site_router
from pontis_chat.routes.test_app import router as test_app_router


def create_app(
    config: AppConfig | None = None,
    *,
    env_file: str | Path = ".env",
    cors_origins: Sequence[str] = (),
    api_docs: bool = True,
) -> FastAPI:
    """Build an app, deferring environment loading until startup.

    ``cors_origins`` lists the origins of pages hosted elsewhere (for example a GitHub Pages site)
    that may call the API from a browser. The page the backend serves itself needs no entry.

    ``api_docs`` serves the interactive API pages and the schema (/docs, /redoc, /openapi.json).
    They are useful in development; a public deployment switches them off.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        initialize_app_config(app, config, env_file=env_file)
        app.state.database_engine = database_engine(
            str(app.state.app_config.database_url)
        )
        try:
            yield
        finally:
            app.state.database_engine.dispose()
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
        return JSONResponse(
            status_code=503, content={"detail": "Database temporarily unavailable."}
        )

    application.include_router(test_app_router)
    application.include_router(chat_router)
    application.include_router(sessions_router)
    application.include_router(report_router)
    application.include_router(site_router)
    return application


# Middleware and the docs routes are fixed before startup, so these two values are read from the
# process environment at import. Everything else is still loaded at startup.
app = create_app(
    cors_origins=[
        origin.strip()
        for origin in os.environ.get("CORS_ALLOWED_ORIGINS", "").split(",")
        if origin.strip()
    ],
    api_docs=os.environ.get("API_DOCS", "true").strip().lower() not in {"false", "0", "no", "off"},
)
