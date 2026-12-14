"""Seller performance and moderator-only review signals."""

from datetime import timedelta
from hashlib import sha256
from statistics import median

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, distinct, func, select
from sqlalchemy.orm import Session, aliased


from crowd.database import get_db
from crowd.demo_weights import MODELS
from crowd.models import (
    Auction,
    AuctionStatus,
    Bid,
    DiscoveryConsent,
    Order,
    OrderStatus,
    User,
    Watchlist,
    now_utc,
)
from crowd.security import current_user

router = APIRouter()


@router.get("/seller")
def seller(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.demo_role!="seller":
        raise HTTPException(403, "Verified seller required")
    now = now_utc()
    since = now - timedelta(days=30)
    own = Auction.seller_id == user.id
    live = select(Auction.id).where(
        own,
        Auction.visibility == "visible",
        Auction.status == AuctionStatus.ACTIVE,
        Auction.start_at <= now,
        Auction.end_at > now,
    )
    completed = select(Auction.id).where(
        own, Auction.status == AuctionStatus.ENDED, Auction.end_at.between(since, now)
    )
    orders = select(func.count(Order.id), func.coalesce(func.sum(Order.item_price_paise), 0)).where(
        Order.auction_id.in_(completed),
        Order.status.in_([OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED]),
    )
    paid, gross = db.execute(orders).one()
    count = db.scalar(select(func.count()).select_from(completed.subquery()))
    bids, bidders = db.execute(
        select(func.count(Bid.id), func.count(distinct(Bid.bidder_id)))
        .join(Auction, Auction.id == Bid.auction_id)
        .where(own, Bid.created_at >= since)
    ).one()
    saves = db.scalar(
        select(func.count()).select_from(Watchlist).where(Watchlist.auction_id.in_(live))
    )
    categories = db.execute(
        select(Auction.category, func.count(Bid.id))
        .join(Bid, Bid.auction_id == Auction.id)
        .where(own, Bid.created_at >= since)
        .group_by(Auction.category)
        .order_by(func.count(Bid.id).desc(), Auction.category)
        .limit(5)
    )
    return {
        "gross_paise": gross,
        "paid": paid,
        "ended": count,
        "bids": bids,
        "bidders": bidders,
        "live_saves": saves,
        "categories": [{"category": name, "bids": n} for name, n in categories],
    }


def signals(count, unique, top, seconds):
    reasons = []
    if count >= 10 and unique <= 2:
        reasons.append("Repeated bidding by a small group")
    if count >= 12 and top / count >= 0.7:
        reasons.append("One bidder accounts for most bids")
    if count >= 8 and seconds <= 60:
        reasons.append("Rapid bidding burst")
    return reasons


def coordinated_activity(shared_lots, paired_bids):
    """Return whether repeated overlap is worth a moderator review."""
    return shared_lots >= 3 and paired_bids >= 6


def velocity_limit(samples):
    """Robust reference distribution of bids per bidder per lot."""
    if len(samples) < 20:
        return None
    center = median(samples)
    mad = median(abs(x - center) for x in samples)
    return center + 4 * max(1.0, 1.4826 * mad)


@router.get("/review")
def review(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.demo_role!="admin":
        raise HTTPException(403,"Admin demo only")
    pairs = (
        select(
            Bid.auction_id,
            Bid.bidder_id,
            func.count().label("n"),
            func.min(Bid.created_at).label("first"),
            func.max(Bid.created_at).label("last"),
        )
        .where(Bid.created_at >= now_utc() - timedelta(hours=24))
        .group_by(Bid.auction_id, Bid.bidder_id)
        .subquery()
    )
    groups = db.execute(
        select(
            pairs.c.auction_id,
            func.sum(pairs.c.n),
            func.count(),
            func.max(pairs.c.n),
            func.min(pairs.c.first),
            func.max(pairs.c.last),
        )
        .group_by(pairs.c.auction_id)
        .having(func.sum(pairs.c.n) >= 8)
        .order_by(func.sum(pairs.c.n).desc())
        .limit(200)
    )
    # Use a separate time window so a current burst cannot raise its own baseline.
    cutoff = now_utc() - timedelta(hours=24)
    history = db.execute(
        select(func.count(), func.count(distinct(Bid.bidder_id)))
        .where(Bid.created_at >= cutoff - timedelta(days=14), Bid.created_at < cutoff)
        .group_by(Bid.auction_id)
        .order_by(func.max(Bid.created_at).desc())
        .limit(1000)
    )
    limit = velocity_limit([n / k for n, k in history if k])
    flags = []
    for lot, total, unique, top, first, last in groups:
        reasons = signals(int(total), unique, top, (last - first).total_seconds())
        if limit is not None and int(total) / unique > limit:
            reasons.append("Bids per bidder unusually high against recent lots")
        if reasons:
            flags.append(
                {"auction_id": lot, "bids": int(total), "bidders": unique, "reasons": reasons}
            )
    # Repeated overlap between two bidders on one seller's auctions is a
    # reviewer clue, never a verdict. Only pseudonymous account references leave SQL.
    peer = aliased(Bid)
    cutoff_pair = now_utc() - timedelta(days=30)
    pair_groups = db.execute(
        select(
            Auction.seller_id,
            Bid.bidder_id,
            peer.bidder_id,
            func.count(distinct(Auction.id)).label("shared_lots"),
            func.count(distinct(Bid.id)).label("left_bids"),
            func.count(distinct(peer.id)).label("right_bids"),
        )
        .select_from(Bid)
        .join(
            peer,
            and_(
                Bid.auction_id == peer.auction_id,
                Bid.bidder_id < peer.bidder_id,
                Bid.created_at >= cutoff_pair,
                peer.created_at >= cutoff_pair,
            ),
        )
        .join(Auction, Auction.id == Bid.auction_id)
        .where(Auction.visibility == "visible")
        .group_by(Auction.seller_id, Bid.bidder_id, peer.bidder_id)
        .having(
            func.count(distinct(Auction.id)) >= 3,
            func.count(distinct(Bid.id)) + func.count(distinct(peer.id)) >= 6,
        )
        .order_by(func.count(distinct(Auction.id)).desc())
        .limit(50)
    )
    relationships = [
        {
            "seller_ref": sha256(str(seller).encode()).hexdigest()[:8],
            "bidder_refs": [
                sha256(str(left).encode()).hexdigest()[:8],
                sha256(str(right).encode()).hexdigest()[:8],
            ],
            "shared_lots": int(lots),
            "paired_bids": int(left_bids + right_bids),
            "signal": "Same bidders appeared on multiple lots from one seller",
        }
        for seller, left, right, lots, left_bids, right_bids in pair_groups
    ]
    cohorts = db.execute(
        select(DiscoveryConsent.variant, func.count(), func.count(DiscoveryConsent.opened_at))
        .where(DiscoveryConsent.served_at >= now_utc() - timedelta(days=30))
        .group_by(DiscoveryConsent.variant)
    )
    return {
        "flags": flags,
        "relationships": relationships,
        "example":signals(16,2,12,45),
        "registry": {"name":"crowd-demo-price","version":1,"run":"c63a94ab38e54bd7978bf9584a67cd64","training":sum(m["train_count"] for m in MODELS.values()),"holdout":sum(m["test_count"] for m in MODELS.values())},
        "experiment": [{"variant": v, "accounts": n, "opened": o} for v, n, o in cohorts],
        "synthetic_mae_paise": {k: v["mae_paise"] for k, v in MODELS.items()},
    }
