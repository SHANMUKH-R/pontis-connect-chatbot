"""Run one demo question through the assistant, for the demo routes.

What keeps a public endpoint with a "safety off" arm safe to leave on:

- A request picks a question by number and an arm by name. No text from the request ever reaches
  the model: the questions and the fictional pages are in this package.
- It has its own small budget, counted in memory, so it cannot use up the limits that protect the
  real chat or run up the model bill.
- Its replies stay out of the staff report and out of the chat metrics.
"""

import logging
import threading
import time
from collections import deque

from pontis_chat.agent.service import ChatReply, ChatService, ChatSettings, build_client
from pontis_chat.agent.tools import ToolContext
from pontis_chat.demo.cases import ARMS, CASES, KNOWLEDGE_BASE, ORG_NAME, summarize
from pontis_chat.observability import event
from pontis_chat.rag import KnowledgeBase

logger = logging.getLogger(__name__)

# One full run of the demo is 14 replies. These allow a room full of people to run it, and stop there.
RUNS_PER_HOUR = 300
RUNS_PER_DAY = 1500


class DemoUnavailable(Exception):
    """No model is configured, so there is nothing to demonstrate."""


class DemoBudgetSpent(Exception):
    def __init__(self, retry_after_seconds: int):
        super().__init__("demo budget spent")
        self.retry_after_seconds = retry_after_seconds


class _DemoChatService(ChatService):
    """The same assistant, minus the bookkeeping that belongs to real member questions."""

    def _log(self, question: str, ctx: ToolContext, reply: ChatReply) -> None:
        """Demo questions are not member questions: nothing is written to the question log."""

    def _observe(self, ctx: ToolContext, reply: ChatReply, seconds: float) -> None:
        """Counted by the demo route instead, so the chat metrics describe members only."""


class DemoRunner:
    def __init__(self, per_hour: int = RUNS_PER_HOUR, per_day: int = RUNS_PER_DAY):
        self._lock = threading.Lock()
        self._services: dict[str, ChatService] = {}
        self._kb: KnowledgeBase | None = None
        self._runs: deque[float] = deque()
        self._per_hour, self._per_day = per_hour, per_day

    def _service(self, arm: str) -> ChatService:
        """Build the assistant for one arm the first time it is asked for. Nothing happens at start-up."""
        with self._lock:
            if arm not in self._services:
                if self._kb is None:
                    self._kb = KnowledgeBase.from_directory(KNOWLEDGE_BASE)
                _, rules, guardrails = ARMS[arm]
                # Every setting that shapes the answer is given here. The model and its key are the
                # only things taken from the environment, so the demo uses the model the site uses.
                settings = ChatSettings(
                    org_name=ORG_NAME,
                    knowledge_base_dir=str(KNOWLEDGE_BASE),
                    agent_rules=rules,
                    guardrails=guardrails,
                    log_evidence=False,
                    spanish_replies=True,
                    meaning_search="off",
                )
                self._services[arm] = _DemoChatService(self._kb, settings, build_client(settings))
            return self._services[arm]

    def _spend(self) -> None:
        now = time.monotonic()
        with self._lock:
            while self._runs and now - self._runs[0] > 86400:
                self._runs.popleft()
            last_hour = [stamp for stamp in self._runs if now - stamp <= 3600]
            if len(last_hour) >= self._per_hour:
                raise DemoBudgetSpent(max(1, int(3600 - (now - last_hour[0]))))
            if len(self._runs) >= self._per_day:
                raise DemoBudgetSpent(max(1, int(86400 - (now - self._runs[0]))))
            self._runs.append(now)

    def model_name(self) -> str | None:
        """The model the demo would call, or None when no model is configured."""
        service = self._service("guarded")
        return service.settings.model_name if service.client is not None else None

    def run(self, number: int, arm: str) -> dict:
        """Ask question `number` (1-based) of the assistant set up as `arm`, and describe its reply."""
        title, question, _ = CASES[number - 1]
        service = self._service(arm)
        if service.client is None:
            raise DemoUnavailable
        self._spend()
        started = time.perf_counter()
        reply = service.answer(question)
        result = summarize(reply, time.perf_counter() - started)
        event(
            logger,
            logging.INFO,
            "demo_answered",
            case=number,
            arm=arm,
            status=result["status"],
            reply_type=result["reply_type"],
            duration_ms=round(result["seconds"] * 1000),
        )
        return {"case": number, "arm": arm, "title": title, "question": question, **result}
