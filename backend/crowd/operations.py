"""Bounded request labels, shared traffic limits and review-only signals."""

import hashlib
import hmac
import json
import logging
import time
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from sqlalchemy import case, delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response

from crowd.adjudication import moderator
from crowd.config import settings
from crowd.database import SessionLocal, engine, get_db
from crowd.models import (
    Auction,
    AuctionStatus,
    AuditLog,
    Bid,
    Order,
    OutboxEvent,
    PaymentIntent,
    RequestBucket,
    User,
    now_utc,
)

router = APIRouter(tags=["operations"])
log = logging.getLogger("crowd.requests")
latency = Histogram("crowd_http_seconds", "Time to response headers", ["route", "method", "status"])
bids = Counter("crowd_bid_requests", "Bid outcomes", ["status"])
callbacks = Counter("crowd_callback_requests", "Provider callbacks", ["status"])
bid_wait = Histogram("crowd_bid_lock_seconds", "Bid key and auction row lock time")


def bucket(path):
    if path.startswith(("/v1/auth/", "/v1/practice/guest")):
        return "auth", settings.auth_per_minute
    if path.startswith("/v1/webhooks/"):
        return "hooks", settings.hooks_per_minute
    if path.startswith("/v1/media/"):
        return "media", settings.media_per_minute
    if path.endswith("/bids"):
        return "bids", settings.bids_per_minute
    return "write", settings.writes_per_minute


def consume(key, minute):
    with SessionLocal.begin() as db:
        stmt = insert(RequestBucket).values(key=key, window=minute, hits=1)
        stmt = stmt.on_conflict_do_update(
            index_elements=["key"],
            set_={
                "window": minute,
                "hits": case((RequestBucket.window == minute, RequestBucket.hits + 1), else_=1),
            },
        )
        count = db.scalar(stmt.returning(RequestBucket.hits))
        if uuid.uuid4().int % 200 == 0:
            db.execute(delete(RequestBucket).where(RequestBucket.window < minute - 5))
        return count


async def observe(request: Request, call_next):
    started = time.monotonic()
    request_id = uuid.uuid4().hex
    status = 500
    try:
        path = request.scope["path"]
        response = None
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and (
            settings.app_env != "development" or settings.enable_limit
        ):
            group, limit = bucket(path)
            peer = request.client.host if request.client else "unknown"
            key = hmac.new(
                settings.jwt_secret.encode(), f"{group}/{peer}".encode(), hashlib.sha256
            ).hexdigest()
            now = int(time.time())
            if await run_in_threadpool(consume, key, now // 60) > limit:
                response = JSONResponse(
                    {"detail": "Too many requests. Please retry shortly."},
                    429,
                    headers={"Retry-After": str(60 - now % 60)},
                )
        if response is None:
            response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("Cache-Control", "no-store")
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "unmatched")
        method = (
            request.method
            if request.method in {"GET", "PUT", "PATCH", "POST", "OPTIONS", "DELETE"}
            else "OTHER"
        )
        elapsed = time.monotonic() - started
        latency.labels(route, method, str(status)).observe(elapsed)
        if route.endswith("/bids") and method == "POST":
            bids.labels(str(status)).inc()
        if route.startswith("/v1/webhooks/"):
            callbacks.labels(str(status)).inc()
        log.info(
            json.dumps(
                {
                    "request_id": request_id,
                    "route": route,
                    "status": status,
                    "ms": round(elapsed * 1000),
                }
            )
        )


@router.get("/internal/metrics")
def metrics(user: User = Depends(moderator), db: Session = Depends(get_db)):
    now = now_utc()
    oldest = db.scalar(
        select(func.min(OutboxEvent.created_at)).where(OutboxEvent.published_at.is_(None))
    )
    due = db.scalar(
        select(func.min(Auction.end_at)).where(
            Auction.status == AuctionStatus.ACTIVE,
            Auction.end_at < now,
            Auction.visibility != "hidden",
        )
    )
    values = {
        "pool_checked_out": engine.pool.checkedout(),
        "db_lock_waiters": db.scalar(
            text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND wait_event_type='Lock'"
            )
        ),
        "outbox_age_seconds": max(0, (now - oldest).total_seconds()) if oldest else 0,
        "settlement_lag_seconds": (now - due).total_seconds() if due else 0,
    }
    for state, count in db.execute(select(Order.status, func.count()).group_by(Order.status)):
        values["orders_" + state.value] = count
    content = generate_latest() + "".join(f"crowd_{k} {v}\n" for k, v in values.items()).encode()
    return Response(content, media_type=CONTENT_TYPE_LATEST)


def flag(db, actor, lot, reason):
    db.add(
        AuditLog(
            actor_id=actor,
            action="risk." + reason,
            entity_type="auction",
            entity_id=lot,
            metadata_json={},
        )
    )


def signals(db, user, lot):
    since = now_utc() - timedelta(minutes=1)
    recent = db.scalar(
        select(func.count())
        .select_from(Bid)
        .where(Bid.bidder_id == user.id, Bid.created_at >= since)
    )
    if recent + 1 == settings.churn_threshold:
        flag(db, user.id, lot.id, "rapid_churn")
    recent_ids = list(
        db.scalars(
            select(Bid.bidder_id)
            .where(Bid.auction_id == lot.id, Bid.created_at >= since)
            .order_by(Bid.created_at.desc())
            .limit(5)
        )
    )
    participants = [user.id, *recent_ids]
    if (
        len(participants) == 6
        and len(set(participants)) == 2
        and participants[::2] == [user.id] * 3
        and len(set(participants[1::2])) == 1
    ):
        flag(db, user.id, lot.id, "alternating_accounts")

    # Advisory ML/rule score: never blocks bids; creates a review signal only.
    try:
        from crowd.ml import score_bidder_risk

        risk = score_bidder_risk(db, user=user, auction=lot)
        if risk["risk_score"] >= 60:
            db.add(
                AuditLog(
                    actor_id=user.id,
                    action="risk.ml_bidder_high",
                    entity_type="auction",
                    entity_id=lot.id,
                    metadata_json={"score": risk["risk_score"], "reasons": risk["reasons"][:5]},
                )
            )
    except Exception:
        # Risk scoring is advisory; bid acceptance remains authoritative.
        log.debug("bid risk scoring skipped", exc_info=True)


@router.get("/v1/moderation/risk")
def risk(user: User = Depends(moderator), db: Session = Depends(get_db)):
    decided = select(AuditLog.entity_id).where(AuditLog.entity_type == "risk_review")
    signals = list(
        db.scalars(
            select(AuditLog)
            .where(AuditLog.action.like("risk.%"), AuditLog.id.not_in(decided))
            .order_by(AuditLog.created_at.desc())
            .limit(100)
        )
    )
    failed = db.execute(
        select(PaymentIntent.buyer_id, func.count())
        .where(
            PaymentIntent.status == "failed",
            PaymentIntent.created_at >= now_utc() - timedelta(days=1),
        )
        .group_by(PaymentIntent.buyer_id)
        .having(func.count() >= settings.failure_threshold)
    )
    return {
        "signals": signals,
        "failed_payments": [{"buyer_id": buyer, "count": n} for buyer, n in failed],
    }


@router.post("/v1/moderation/risk/{signal_id}")
def resolve(
    signal_id: uuid.UUID,
    escalate: bool,
    user: User = Depends(moderator),
    db: Session = Depends(get_db),
):
    item = db.get(AuditLog, signal_id, with_for_update=True)
    if not item or not item.action.startswith("risk.") or item.actor_id == user.id:
        raise HTTPException(404, "Review unavailable")
    if db.scalar(
        select(AuditLog.id).where(
            AuditLog.entity_type == "risk_review", AuditLog.entity_id == signal_id
        )
    ):
        raise HTTPException(409, "Already reviewed")
    db.add(
        AuditLog(
            actor_id=user.id,
            action="escalated" if escalate else "dismissed",
            entity_type="risk_review",
            entity_id=signal_id,
            metadata_json={},
        )
    )
    db.commit()
    return {"reviewed": True}
