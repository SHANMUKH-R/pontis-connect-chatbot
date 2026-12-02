"""Routes for the presentation page's model demo.

`GET /demo` lists the questions. `POST /demo/run` asks one of them, chosen by number, of the
assistant with the safety layers off or on. Nothing a visitor types reaches the model here.
"""

from functools import lru_cache
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from pontis_chat.demo import ARMS, CASES, DemoBudgetSpent, DemoRunner, DemoUnavailable

router = APIRouter(prefix="/demo", tags=["demo"])


@lru_cache(maxsize=1)
def get_demo_runner() -> DemoRunner:
    return DemoRunner()


class DemoRequest(BaseModel):
    case: int = Field(ge=1, le=len(CASES))
    arm: Literal["bare", "rules", "guarded"]


@router.get("")
def demo_info() -> dict:
    """What the demo can run, and with which model. `enabled` is false when no model is configured."""
    model = get_demo_runner().model_name()
    return {
        "enabled": model is not None,
        "model": model,
        "arms": {arm: label for arm, (label, _, _) in ARMS.items()},
        "cases": [
            {"number": number, "title": title, "question": question, "watch": watch}
            for number, (title, question, watch) in enumerate(CASES, start=1)
        ],
    }


@router.post("/run")
def demo_run(body: DemoRequest) -> dict:
    try:
        return get_demo_runner().run(body.case, body.arm)
    except DemoUnavailable:
        raise HTTPException(503, "No model is configured for the demo.") from None
    except DemoBudgetSpent as spent:
        raise HTTPException(
            429, "The demo has been run many times. Try again later.", headers={"Retry-After": str(spent.retry_after_seconds)}
        ) from None
