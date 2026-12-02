"""Postgres-backed limits shared by workers and preserved across restarts."""

import hashlib
import logging
from datetime import timedelta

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


# One statement does the cleanup, the counting and the reservation, so a request costs two database
# round trips here instead of seven. It runs after the lock below, never in the same statement: a
# statement sees the table as it was when the statement began, so counting in the statement that
# takes the lock could miss a row another request committed while this one waited.
RESERVE = text(
    """
    WITH clock AS (SELECT clock_timestamp() AS now),
    bounds AS (
        SELECT now, date_trunc('day', now, 'UTC') AS today, now - interval '60 seconds' AS cutoff FROM clock
    ),
    purged AS (
        DELETE FROM request_budget USING bounds WHERE request_budget.time < LEAST(bounds.today, bounds.cutoff)
    ),
    counts AS (
        SELECT
            count(*) FILTER (WHERE b.ip_hash = :ip AND b.time > bounds.cutoff) AS recent,
            min(b.time) FILTER (WHERE b.ip_hash = :ip AND b.time > bounds.cutoff) AS oldest,
            count(*) FILTER (WHERE b.time >= bounds.today) AS daily,
            count(*) FILTER (WHERE b.ip_hash = :ip AND b.time >= bounds.today) AS visitor_daily
        FROM bounds LEFT JOIN request_budget b ON b.time >= LEAST(bounds.today, bounds.cutoff)
    ),
    reserved AS (
        INSERT INTO request_budget (ip_hash, time)
        SELECT :ip, bounds.now FROM bounds, counts
        WHERE counts.recent < :per_minute
          AND counts.daily < :daily_cap
          AND (NOT CAST(:from_proxy AS boolean) OR counts.visitor_daily < :visitor_cap)
        RETURNING 1
    )
    SELECT bounds.now, bounds.today, counts.recent, counts.oldest, counts.daily, counts.visitor_daily,
           EXISTS (SELECT 1 FROM reserved) AS reserved
    FROM bounds, counts
    """
)


def enforce_limits(request: Request, db: DatabaseDep, config: AppConfigDep) -> None:
    address, from_proxy = visitor_address(request, config.client_ip_header)
    ip_hash = hashlib.sha256(address.encode()).hexdigest()
    with db.begin():
        # Serialize the short reservation transaction so concurrent workers cannot
        # overspend either budget. The model call runs after this lock is released.
        db.execute(text("SELECT pg_advisory_xact_lock(72419283)"))
        row = db.execute(
            RESERVE,
            {
                "ip": ip_hash,
                "per_minute": config.requests_per_minute,
                "daily_cap": config.daily_request_cap,
                # Without a proxy-reported address every visitor shares one bucket, and a per-visitor
                # daily cap would cap the whole site, so it applies only to reported addresses.
                "from_proxy": from_proxy,
                "visitor_cap": config.daily_requests_per_visitor,
            },
        ).one()
        if row.reserved:
            return
        if row.recent >= config.requests_per_minute:
            retry = max(1, int((row.oldest + timedelta(seconds=60) - row.now).total_seconds()) + 1)
            _refused("per_minute", from_proxy)
            raise HTTPException(429, "Too many requests. Try again shortly.", headers={"Retry-After": str(retry)})
        retry = max(1, int((row.today + timedelta(days=1) - row.now).total_seconds()) + 1)
        _refused("daily" if row.daily >= config.daily_request_cap else "visitor_daily", from_proxy)
        raise HTTPException(429, "Daily request budget exhausted.", headers={"Retry-After": str(retry)})
