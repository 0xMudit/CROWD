"""Personal recommendations, public related lots, and seller-only forecasts."""

import math
import re
import uuid
from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from prometheus_client import Counter as MetricCounter
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from crowd.config import settings
from crowd.database import get_db
from crowd.demo_weights import MODELS
from crowd.events import record_event
from crowd.find import install
from crowd.insights import router as insights_router
from crowd.models import (
    Auction,
    AuctionStatus,
    DiscoveryConsent,
    Order,
    OrderStatus,
    User,
    UserEvent,
    now_utc,
)
from crowd.pricing import CONDITIONS, estimate, fit
from crowd.security import current_user


def private(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/v1/discovery", tags=["discovery"], dependencies=[Depends(private)])
router.include_router(insights_router)
SERVED = MetricCounter("crowd_recommendation_sets", "Account result sets served", ["variant"])
FORECASTS = MetricCounter("crowd_price_forecasts", "Seller forecasts by source", ["source"])
SIGNALS = {"detail_view": 1, "watch_add": 3, "watch_remove": -2, "bid": 5}


class Consent(BaseModel):
    enabled: StrictBool


class Forecast(BaseModel):
    category: str = Field(max_length=40)
    condition: str = Field(max_length=24)
    starting_price_paise: int = Field(gt=0, le=2_000_000_000, strict=True)


def live():
    now = now_utc()
    return (
        select(Auction)
        .where(
            Auction.status == AuctionStatus.ACTIVE,
            Auction.visibility == "visible",
            Auction.start_at <= now,
            Auction.end_at > now,
        )
        .order_by(Auction.end_at, Auction.id)
    )


install(router, live)


def vector(a):
    terms = set(re.findall(r"\w{2,}", a.title.casefold())) - {"in", "for", "and", "with", "the"}
    result = {
        "cat:" + a.category: 3.0,
        "condition:" + a.condition: 0.8,
        "price:" + str(int(math.log2(a.starting_price_paise))): 1.2,
    }
    result.update({"word:" + w: 1.6 for w in terms})
    norm = math.sqrt(sum(v * v for v in result.values()))
    return {k: v / norm for k, v in result.items()}


def rank(candidates, history, diversify=False, collaborative=None):
    # Rocchio relevance feedback. Learn a preference vector from positive and negative examples.
    profile = Counter()
    seen = set()
    for a, strength in history:
        seen.add(a.id)
        profile.update({k: v * strength for k, v in vector(a).items()})
    scored = []
    content_scores = []
    for a in candidates:
        if a.id in seen:
            continue
        score = sum(profile[k] * v for k, v in vector(a).items())
        content_scores.append((score, a))
    max_content = max((abs(score) for score, _ in content_scores), default=0) or 1
    max_collaborative = max((collaborative or {}).values(), default=0) or 1
    for content_score, a in content_scores:
        social_score = (collaborative or {}).get(a.id, 0) / max_collaborative
        blended = (
            0.7 * content_score / max_content + 0.3 * social_score
            if collaborative
            else content_score
        )
        scored.append((blended, a, content_score, social_score))
    scored.sort(key=lambda pair: -pair[0])
    if diversify:
        counts = Counter()

        def penalty(pair):
            category = pair[1].category
            counts[category] += 1
            return counts[category] > 2

        scored.sort(key=penalty)
    return [
        {
            "id": a.id,
            "title": a.title,
            "image_urls": a.image_urls[:1],
            "category": a.category,
            "city": a.city,
            "price_paise": a.current_bid_paise or a.starting_price_paise,
            "end_at": a.end_at,
            "reason": (
                "Popular with similar shoppers"
                if social_score >= 0.5 and collaborative
                else "Matches your activity"
                if content_score > 0
                else "Ending soon"
            ),
        }
        for score, a, content_score, social_score in scored[:6]
    ]


def collaborative_scores(db, user_id, history, now):
    history_ids = {item.id for item, _ in history}
    if not history_ids:
        return {}
    since = now - timedelta(days=30)
    neighbors = (
        select(UserEvent.user_id)
        .join(DiscoveryConsent, DiscoveryConsent.user_id == UserEvent.user_id)
        .where(
            UserEvent.auction_id.in_(history_ids),
            UserEvent.user_id != user_id,
            UserEvent.created_at >= since,
            UserEvent.event_type.in_(("detail_view", "watch_add", "bid")),
        )
        .distinct()
    )
    rows = db.execute(
        select(UserEvent.auction_id, func.count(func.distinct(UserEvent.user_id)))
        .join(DiscoveryConsent, DiscoveryConsent.user_id == UserEvent.user_id)
        .where(
            UserEvent.user_id.in_(neighbors),
            UserEvent.auction_id.is_not(None),
            UserEvent.auction_id.not_in(history_ids),
            UserEvent.created_at >= since,
            UserEvent.event_type.in_(("detail_view", "watch_add", "bid")),
        )
        .group_by(UserEvent.auction_id)
        .order_by(func.count(func.distinct(UserEvent.user_id)).desc())
        .limit(500)
    )
    return {auction_id: count for auction_id, count in rows}


@router.put("/preferences")
def preferences(body: Consent, db: Session = Depends(get_db), user: User = Depends(current_user)):
    db.execute(
        select(User.id).where(User.id == user.id, User.is_active.is_(True)).with_for_update()
    ).scalar_one()
    consent = db.scalar(
        select(DiscoveryConsent).where(DiscoveryConsent.user_id == user.id).with_for_update()
    )
    if not body.enabled or not consent:
        db.execute(delete(UserEvent).where(UserEvent.user_id == user.id))
    if body.enabled and not consent:
        db.add(DiscoveryConsent(user_id=user.id))
    if not body.enabled and consent:
        db.delete(consent)
    db.commit()
    return {"enabled": body.enabled}


@router.post("/views/{auction_id}", status_code=204)
def view(auction_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if db.scalar(live().where(Auction.id == auction_id, Auction.seller_id != user.id)):
        record_event(
            db, event_type="detail_view", user_id=user.id, auction_id=auction_id, commit=True
        )


@router.get("/picks")
def picks(db: Session = Depends(get_db), user: User = Depends(current_user)):
    consent = db.get(DiscoveryConsent, user.id)
    if not consent:
        return {"enabled": False, "items": []}
    now = now_utc()
    rows = db.execute(
        select(Auction, UserEvent.event_type, UserEvent.created_at)
        .join(UserEvent, UserEvent.auction_id == Auction.id)
        .where(
            UserEvent.user_id == user.id,
            UserEvent.created_at >= max(consent.created_at, now - timedelta(days=30)),
            Auction.visibility == "visible",
            Auction.seller_id != user.id,
        )
        .order_by(UserEvent.created_at.desc())
        .limit(200)
    )
    history = [
        (a, SIGNALS[k] * 0.5 ** ((now - t).total_seconds() / 604800))
        for a, k, t in rows
        if k in SIGNALS
    ]
    variant = "variety" if user.id.int % 2 else "relevance"
    candidates = list(db.scalars(live().where(Auction.seller_id != user.id).limit(500)))
    social = collaborative_scores(db, user.id, history, now)
    items = rank(candidates, history, variant == "variety", social)
    if items and (not consent.served_at or consent.served_at < now - timedelta(days=30)):
        locked = db.scalar(
            select(DiscoveryConsent)
            .where(DiscoveryConsent.user_id == user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if not locked:
            return {"enabled": False, "items": []}
        if not locked.served_at or locked.served_at < now - timedelta(days=30):
            locked.variant = variant
            locked.served_at = now
            locked.opened_at = None
            locked.served_ids = [str(a["id"]) for a in items]
            db.commit()
    SERVED.labels(variant).inc()
    return {"enabled": True, "items": items}


@router.post("/opened/{auction_id}", status_code=204)
def opened(
    auction_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    row = db.scalar(
        select(DiscoveryConsent).where(DiscoveryConsent.user_id == user.id).with_for_update()
    )
    if (
        row
        and row.served_at
        and row.served_at >= now_utc() - timedelta(hours=24)
        and not row.opened_at
        and str(auction_id) in (row.served_ids or [])
    ):
        row.opened_at = now_utc()
        db.commit()


@router.get("/similar/{auction_id}")
def similar(auction_id: uuid.UUID, db: Session = Depends(get_db)):
    source = db.scalar(live().where(Auction.id == auction_id))
    if not source:
        raise HTTPException(404, "Auction unavailable")
    matches = rank(
        db.scalars(
            live().where(Auction.category == source.category, Auction.id != auction_id).limit(500)
        ),
        [(source, 1)],
    )
    return {"items": [{**item, "reason": "Same category"} for item in matches]}


@router.post("/forecast")
def forecast(data: Forecast, db: Session = Depends(get_db), user: User = Depends(current_user)):
    if not user.is_seller_verified:
        raise HTTPException(403, "Seller verification required")
    if data.category not in MODELS or data.condition not in CONDITIONS:
        raise HTTPException(422, "Choose a supported category and condition")
    start = data.starting_price_paise
    if settings.app_env == "development":
        model = MODELS[data.category]
        if not 20000 <= start <= 7500000:
            raise HTTPException(422, "Demo prices cover ₹200 to ₹75,000.")
        weights = model["weights"]
        source = "Synthetic demo sales"
        count = model["train_count"]
        margin = model["p90_abs_error_paise"]
        coverage = model["holdout_coverage"]
    else:
        if settings.simulate_checkout:
            raise HTTPException(409, "Practice orders are excluded.")
        rows = db.execute(
            select(Auction.condition, Auction.starting_price_paise, Order.item_price_paise)
            .join(Order, Order.auction_id == Auction.id)
            .where(
                Order.status == OrderStatus.DELIVERED,
                Auction.category == data.category,
                Auction.visibility == "visible",
                Auction.starting_price_paise.between(start // 3, start * 3),
            )
            .order_by(Auction.end_at.desc())
            .limit(300)
        ).all()
        if len(rows) < 50:
            raise HTTPException(409, "Need at least 50 comparable delivered orders for an interval.")
        split = max(30, int(len(rows) * 0.8))
        train_rows, recent_holdout = rows[split:], rows[:split]
        weights = fit(train_rows)
        errors = sorted(
            abs(estimate(weights, condition, start) - final)
            for condition, start, final in recent_holdout
        )
        margin = errors[max(0, math.ceil(0.9 * len(errors)) - 1)]
        coverage = sum(error <= margin for error in errors) / len(errors)
        source = "Delivered orders · recent 20% holdout"
        count = len(train_rows)
    FORECASTS.labels(source).inc()
    point = estimate(weights, data.condition, start)
    return {
        "final_paise": point,
        "lower_paise": max(0, point - margin),
        "upper_paise": min(2_000_000_000, point + margin),
        "absolute_error_p90_paise": margin,
        "holdout_coverage": coverage,
        "source": source,
        "sample_count": count,
    }
