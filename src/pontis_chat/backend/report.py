"""Summarize the question log: what members ask, and what the website does not answer."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

# Every logged question falls into exactly one group, decided from what the assistant recorded:
#   blocked     stopped by a guardrail before any search (crisis, spam, injection attempt)
#   unrelated   not about the organization at all
#   declined    about the organization, but a request the assistant must not fulfil
#               (take an action, look up a person) - not a gap in the website
#   answered    the knowledge base contained the answer
#   gap         about the organization, and the knowledge base did not contain the answer
#   unlabelled  the assistant recorded no judgement (model unavailable, or search-only mode)
SCOPES = ("answered", "gap", "declined", "unrelated", "blocked", "unlabelled")

_SCOPED = """
    WITH scoped AS (
        SELECT id, time, question, first_visit, coalesce(topic, 'unclassified') AS topic,
            CASE
                WHEN mode = 'guardrail' THEN 'blocked'
                WHEN topic = 'out_of_scope' THEN 'unrelated'
                WHEN flags @> '["reply_type:decline"]'::jsonb THEN 'declined'
                WHEN answerable IS TRUE THEN 'answered'
                WHEN answerable IS FALSE THEN 'gap'
                ELSE 'unlabelled'
            END AS scope
        FROM question_log
        WHERE time >= :since
    )
"""


def _questions(
    db: Session, since: datetime, scope: str, limit: int
) -> list[dict[str, Any]]:
    rows = db.execute(
        text(
            _SCOPED
            + """
            SELECT question, topic, count(*) AS times_asked, max(time) AS last_asked
            FROM scoped WHERE scope = :scope
            GROUP BY question, topic
            ORDER BY times_asked DESC, last_asked DESC
            LIMIT :limit
            """
        ),
        {"since": since, "scope": scope, "limit": limit},
    )
    return [dict(row) for row in rows.mappings()]


def _tally(rows: Any) -> tuple[dict[str, int], list[dict[str, Any]]]:
    """Add up rows of (topic, scope, n) into totals per group and per topic."""
    by_scope = dict.fromkeys(SCOPES, 0)
    topics: dict[str, dict[str, Any]] = {}
    for row in rows:
        by_scope[row["scope"]] += row["n"]
        topic = topics.setdefault(
            row["topic"],
            {"topic": row["topic"], "total": 0, **dict.fromkeys(SCOPES, 0)},
        )
        topic[row["scope"]] += row["n"]
        topic["total"] += row["n"]
    return by_scope, sorted(topics.values(), key=lambda topic: -topic["total"])


def _first_time(db: Session, since: datetime) -> dict[str, Any]:
    """What first-time visitors asked: how many, about what, and their most common questions.

    A question counts here when the visitor had answered yes to "Is this your first time on this
    website?" within the previous day. Questions asked before a visitor answered are counted as
    unknown, not as returning.
    """
    counts = (
        db.execute(
            text("""
                SELECT count(*) FILTER (WHERE first_visit IS TRUE) AS first_time,
                       count(*) FILTER (WHERE first_visit IS FALSE) AS returning,
                       count(*) FILTER (WHERE first_visit IS NULL) AS unknown
                FROM question_log WHERE time >= :since
            """),
            {"since": since},
        )
        .mappings()
        .one()
    )
    by_scope, topics = _tally(
        db.execute(
            text(
                _SCOPED
                + "SELECT topic, scope, count(*) AS n FROM scoped WHERE first_visit IS TRUE GROUP BY topic, scope"
            ),
            {"since": since},
        ).mappings()
    )
    questions = db.execute(
        text(
            _SCOPED
            + """
            SELECT question, topic, scope, count(*) AS times_asked, max(time) AS last_asked
            FROM scoped WHERE first_visit IS TRUE
            GROUP BY question, topic, scope
            ORDER BY times_asked DESC, last_asked DESC
            LIMIT 50
            """
        ),
        {"since": since},
    )
    return {
        "total": counts["first_time"],
        "returning": counts["returning"],
        "unknown": counts["unknown"],
        "scopes": by_scope,
        "topics": topics,
        "questions": [dict(row) for row in questions.mappings()],
    }


def build_report(db: Session, days: int) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=days)
    by_scope, topics = _tally(
        db.execute(
            text(
                _SCOPED
                + "SELECT topic, scope, count(*) AS n FROM scoped GROUP BY topic, scope"
            ),
            {"since": since},
        ).mappings()
    )

    usage = (
        db.execute(
            text("""
                SELECT count(*) AS questions, coalesce(sum(u.input_tokens), 0) AS input_tokens,
                       coalesce(sum(u.output_tokens), 0) AS output_tokens
                FROM token_usage u JOIN question_log q ON q.id = u.question_log_id
                WHERE q.time >= :since
            """),
            {"since": since},
        )
        .mappings()
        .one()
    )
    return {
        "days": days,
        "since": since,
        "total": sum(by_scope.values()),
        "scopes": by_scope,
        "topics": topics,
        "gaps": _questions(db, since, "gap", 100),
        "unrelated": _questions(db, since, "unrelated", 50),
        "first_time": _first_time(db, since),
        "token_usage": dict(usage),
    }
