from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from pontis_chat.dependency_injectors import AppConfigDep

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: str


@router.get("/health", response_model=HealthResponse)
async def health(config: AppConfigDep) -> HealthResponse:
    return HealthResponse(status=config.health_status)


@router.get("/health/db", response_model=HealthResponse, responses={503: {"model": HealthResponse}})
def database_health(request: Request, response: Response) -> HealthResponse:
    """Whether the database answers. Says only Ok or Unavailable, and is checked at most every 15 s."""
    answered, _seconds = request.app.state.database_health.check()
    if not answered:
        response.status_code = 503
    return HealthResponse(status="Ok" if answered else "Unavailable")
