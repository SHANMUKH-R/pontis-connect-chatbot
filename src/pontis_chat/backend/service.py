"""Override only the existing log sink; the inherited answer pipeline is unchanged."""

import json
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from pontis_chat.agent.service import ChatReply, ChatService
from pontis_chat.agent.tools import ToolContext
from pontis_chat.guardrails.checks import redact_pii


class PersistentChatService(ChatService):
    def __init__(
        self,
        base: ChatService,
        db: Session,
        session_id: UUID | None = None,
        first_visit: bool | None = None,
    ):
        super().__init__(base.kb, base.settings, base.client)
        self.db = db
        self.session_id = session_id
        self.first_visit = first_visit

    def _log(self, question: str, ctx: ToolContext, reply: ChatReply) -> None:
        # Evaluation runs with LOG_EVIDENCE=true also need the answer and the passages the model
        # was shown, which eval/groundedness.py reads from the file log.
        if self.settings.log_evidence:
            super()._log(question, ctx, reply)
        # Always redact stored content, including when evaluation disables guardrails.
        # One statement writes the log row and, only when a model was called, its token usage.
        # A reply that used no model stores no usage row instead of a row of zeros.
        self.db.execute(
            text("""
                WITH logged AS (
                    INSERT INTO question_log
                        (session_id, time, question, topic, answerable, status, mode, flags, sources,
                         first_visit)
                    VALUES (:session_id, :time, :question, :topic, :answerable, :status, :mode,
                            CAST(:flags AS jsonb), CAST(:sources AS jsonb), :first_visit)
                    RETURNING id
                )
                INSERT INTO token_usage (question_log_id, input_tokens, output_tokens, model)
                SELECT id, CAST(:input_tokens AS bigint), CAST(:output_tokens AS bigint), :model
                FROM logged
                WHERE CAST(:input_tokens AS bigint) + CAST(:output_tokens AS bigint) > 0
            """),
            {
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "model": self.settings.model_name,
                "session_id": self.session_id,
                "first_visit": self.first_visit,
                "time": datetime.now(UTC),
                "question": redact_pii(question)[0],
                "topic": redact_pii(ctx.topic)[0] if ctx.topic else None,
                "answerable": ctx.answerable,
                "status": reply.status,
                "mode": reply.mode,
                "flags": json.dumps([redact_pii(flag)[0] for flag in reply.flags]),
                "sources": json.dumps(
                    [redact_pii(source["url"])[0] for source in reply.sources]
                ),
            },
        )
