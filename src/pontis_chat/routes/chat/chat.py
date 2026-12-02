from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints

from pontis_chat.agent.service import ChatService, get_chat_service
from pontis_chat.backend.database import DatabaseDep
from pontis_chat.backend.limits import enforce_limits
from pontis_chat.backend.service import PersistentChatService

router = APIRouter(tags=["chat"])

ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]


# The page lets a member type 2,000 characters. A question over the guardrail's own limit still
# gets its polite refusal; these caps only stop a request far larger than the page can send.
EarlierQuestion = Annotated[str, StringConstraints(max_length=2000)]


class ChatRequest(BaseModel):
    question: str = Field(default="", max_length=4000)
    history: list[EarlierQuestion] = Field(default_factory=list, max_length=20)
    # What the visitor answered to "Is this your first time on this website?": true for a
    # newcomer inside their first day, false otherwise, absent when they have not answered.
    first_visit: bool | None = None


class Source(BaseModel):
    title: str
    url: str


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    status: str
    retrieved: list[str]
    mode: str
    flags: list[str]


@router.post(
    "/chat", response_model=ChatResponse, dependencies=[Depends(enforce_limits)]
)
def chat(body: ChatRequest, service: ChatServiceDep, db: DatabaseDep) -> ChatResponse:
    # The service gets the member's own words: its input guardrail does the redaction and reports
    # it in the flags, and the guardrails-off evaluation arm has to see the question as typed.
    # PersistentChatService redacts what it stores in both cases.
    with db.begin():
        reply = PersistentChatService(service, db, first_visit=body.first_visit).answer(body.question, body.history)
    return ChatResponse(
        answer=reply.answer,
        sources=[Source(**source) for source in reply.sources],
        status=reply.status,
        retrieved=reply.retrieved,
        mode=reply.mode,
        flags=reply.flags,
    )
