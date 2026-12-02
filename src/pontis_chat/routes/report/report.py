import logging
import secrets
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Response
from fastapi.responses import FileResponse

from pontis_chat.backend.database import DatabaseDep
from pontis_chat.backend.report import build_report
from pontis_chat.dependency_injectors import AppConfigDep
from pontis_chat.observability import event

logger = logging.getLogger(__name__)

router = APIRouter(tags=["report"])

# The page is kept inside the package so it ships in the image. It holds no data of its own.
PAGE = Path(__file__).with_name("report.html")


@router.get("/report", include_in_schema=False)
def report_page() -> FileResponse:
    return FileResponse(
        PAGE, media_type="text/html", headers={"Cache-Control": "no-store"}
    )


@router.get("/report/data")
def report_data(
    db: DatabaseDep,
    config: AppConfigDep,
    response: Response,
    authorization: Annotated[str | None, Header()] = None,
    days: Annotated[int, Query(ge=1, le=365)] = 30,
):
    """The numbers behind the report. Members' questions are staff-only, so a token is required."""
    expected = config.report_token.get_secret_value() if config.report_token else ""
    if not expected:
        raise HTTPException(404, "The report is not enabled on this server.")
    supplied = (
        authorization.removeprefix("Bearer ")
        if authorization and authorization.startswith("Bearer ")
        else ""
    )
    if not secrets.compare_digest(supplied.encode(), expected.encode()):
        event(logger, logging.WARNING, "report_refused", token_supplied=bool(supplied))
        raise HTTPException(
            401,
            "Wrong or missing report token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    response.headers["Cache-Control"] = "no-store"
    report = build_report(db, days)
    event(logger, logging.INFO, "report_served", days=days, questions=report["total"])
    return report
