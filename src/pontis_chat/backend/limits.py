"""Postgres-backed limits shared by workers and preserved across restarts."""

import hashlib
import logging
from datetime import UTC, timedelta

from fastapi import HTTPException, Request
from sqlalchemy import text

from pontis_chat.backend.database import DatabaseDep
from pontis_chat.dependency_injectors import AppConfigDep
from pontis_chat.observability import event, metrics

logger = logging.getLogger(__name__)


def visitor_address(request: Request, header: str) -> tuple[str, bool]:
    """Return the address to limit by, and whether the hosting proxy reported it.

    Behind a hosting proxy every request connects from the proxy, so all visitors look like one
    address. ``header`` names the header in which that proxy reports the visitor. It is read only
    when configured: a header such as X-Forwarded-For can be set by the caller, so it is never
    trusted by default.
    """
    reported = request.headers.get(header, "").strip() if header else ""
    if reported:
        return reported[:64], True
    return (request.client.host if request.client else "unknown"), False


def _refused(limit: str, from_proxy: bool) -> None:
    # Which limit, and whether the visitor's own address was known. Never the address.
    event(logger, logging.WARNING, "request_refused", limit=limit, visitor_address_known=from_proxy)
    metrics.rate_limited(limit)


def enforce_limits(request: Request, db: DatabaseDep, config: AppConfigDep) -> None:
    address, from_proxy = visitor_address(request, config.client_ip_header)
    ip_hash = hashlib.sha256(address.encode()).hexdigest()
    with db.begin():
        # Serialize the short reservation transaction so concurrent workers cannot
        # overspend either budget. The model call runs after this lock is released.
        db.execute(text("SELECT pg_advisory_xact_lock(72419283)"))
        now = db.scalar(text("SELECT clock_timestamp()"))
        today = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        cutoff = now - timedelta(seconds=60)
        db.execute(
            text("DELETE FROM request_budget WHERE time < :cutoff"),
            {"cutoff": min(today, cutoff)},
        )
        recent = db.execute(
            text(
                "SELECT count(*), min(time) FROM request_budget WHERE ip_hash = :ip AND time > :cutoff"
            ),
            {"ip": ip_hash, "cutoff": cutoff},
        ).one()
        daily = db.scalar(
            text("SELECT count(*) FROM request_budget WHERE time >= :today"),
            {"today": today},
        )
        if recent[0] >= config.requests_per_minute:
            retry = max(
                1, int((recent[1] + timedelta(seconds=60) - now).total_seconds()) + 1
            )
            _refused("per_minute", from_proxy)
            raise HTTPException(
                429,
                "Too many requests. Try again shortly.",
                headers={"Retry-After": str(retry)},
            )
        # Without a proxy-reported address every visitor shares one bucket, and a per-visitor
        # daily cap would cap the whole site, so it applies only to reported addresses.
        visitor_daily = (
            db.scalar(
                text("SELECT count(*) FROM request_budget WHERE ip_hash = :ip AND time >= :today"),
                {"ip": ip_hash, "today": today},
            )
            if from_proxy
            else 0
        )
        if daily >= config.daily_request_cap or visitor_daily >= config.daily_requests_per_visitor:
            retry = max(1, int((today + timedelta(days=1) - now).total_seconds()) + 1)
            _refused("daily" if daily >= config.daily_request_cap else "visitor_daily", from_proxy)
            raise HTTPException(
                429,
                "Daily request budget exhausted.",
                headers={"Retry-After": str(retry)},
            )
        db.execute(
            text("INSERT INTO request_budget (ip_hash, time) VALUES (:ip, :time)"),
            {"ip": ip_hash, "time": now},
        )
