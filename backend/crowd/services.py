import hashlib
import time
import uuid
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from crowd.models import (
    Auction,
    AuctionStatus,
    AuditLog,
    Bid,
    IdempotencyRecord,
    Order,
    OrderClaim,
    OrderStatus,
    OutboxEvent,
    User,
    now_utc,
)
from crowd.operations import bid_wait, flag, signals


def bid_increment_paise(price_paise: int) -> int:
    """Transparent progressive increments: ₹100 / ₹500 / ₹1,000 / ₹5,000."""
    if price_paise < 1_000_000:  # below ₹10,000
        return 10_000
    if price_paise < 10_000_000:  # below ₹1,00,000
        return 50_000
    if price_paise < 100_000_000:  # below ₹10,00,000
        return 100_000
    return 500_000


def next_bid_paise(auction: Auction) -> int | None:
    if auction.current_bid_paise is None:
        return auction.starting_price_paise
    amount = auction.current_bid_paise + bid_increment_paise(auction.current_bid_paise)
    return amount if amount <= 2_000_000_000 else None


def _outbox(db: Session, topic: str, aggregate_id: uuid.UUID, payload: dict) -> None:
    db.add(OutboxEvent(topic=topic, aggregate_id=aggregate_id, payload=payload))


def queue_ending_soon_events(db: Session, limit: int = 100) -> int:
    """Queue one deterministic notice event per active auction nearing its end."""
    now = now_utc()
    auctions = db.scalars(
        select(Auction)
        .where(
            Auction.visibility == "visible",
            Auction.status == AuctionStatus.ACTIVE,
            Auction.end_at > now,
            Auction.end_at <= now + timedelta(minutes=10),
        )
        .order_by(Auction.end_at, Auction.id)
        .limit(limit)
    ).all()
    created = 0
    for auction in auctions:
        event_id = uuid.uuid5(
            uuid.NAMESPACE_URL,
            f"crowd:auction-ending-soon:{auction.id}:{auction.end_at.isoformat()}",
        )
        result = db.scalar(
            insert(OutboxEvent)
            .values(
                id=event_id,
                topic="auction.ending_soon",
                aggregate_id=auction.id,
                payload={"auction_id": str(auction.id)},
            )
            .on_conflict_do_nothing(index_elements=["id"])
            .returning(OutboxEvent.id)
        )
        created += result is not None
    db.commit()
    return created


def place_bid(db: Session, user: User, auction_id: uuid.UUID, amount: int, key: str) -> dict:
    if not key or len(key) > 128:
        raise HTTPException(400, "A valid Idempotency-Key header is required")
    request_hash = hashlib.sha256(f"{auction_id}:{amount}".encode()).hexdigest()
    lock_key = int.from_bytes(
        hashlib.blake2b(f"{user.id}:{key}".encode(), digest_size=8).digest(), "big", signed=True
    )
    try:
        # Serialize the idempotency key and auction across API replicas.
        started=time.monotonic()
        db.execute(select(func.pg_advisory_xact_lock(lock_key)))
        # A row lock serializes bids for one auction across API replicas.
        auction = db.scalar(select(Auction).where(Auction.id == auction_id).with_for_update())
        bid_wait.observe(time.monotonic()-started)
        if auction is None:
            raise HTTPException(404, "Auction not found")
        previous = db.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.actor_id == user.id,
                IdempotencyRecord.operation == "place_bid",
                IdempotencyRecord.key == key,
            )
        )
        if previous:
            if previous.request_hash != request_hash:
                raise HTTPException(409, "Idempotency key was already used for a different bid")
            db.commit()
            return {**previous.response_body, "replayed": True}
        now = now_utc()
        if auction.visibility != "visible" or auction.status != AuctionStatus.ACTIVE:
            raise HTTPException(409, "Auction is not accepting bids")
        if now < auction.start_at or now >= auction.end_at:
            raise HTTPException(409, "Auction is outside its bidding window")
        if auction.seller_id == user.id:
            flag(db,user.id,auction.id,"seller_conflict")
            db.commit()
            raise HTTPException(403, "Sellers cannot bid on their own auction")
        minimum = next_bid_paise(auction)
        if minimum is None:
            raise HTTPException(409, "Auction reached the maximum supported bid")
        if amount < minimum:
            raise HTTPException(
                409,
                "Bid is below the current minimum",
                headers={"X-Minimum-Bid-Paise": str(minimum)},
            )
        if amount > 2_000_000_000:
            raise HTTPException(422, "Bid exceeds the supported maximum")

        bid = Bid(id=uuid.uuid4(), auction_id=auction.id, bidder_id=user.id, amount_paise=amount)
        signals(db,user,auction)
        db.add(bid)
        previous_end_at = auction.end_at
        auction.current_bid_paise = amount
        auction.leading_bidder_id = user.id
        if (
            auction.end_at - now <= timedelta(seconds=120)
            and auction.extension_count < auction.max_extensions
        ):
            auction.end_at += timedelta(seconds=120)
            auction.extension_count += 1
        result = {
            "bid_id": str(bid.id),
            "auction_id": str(auction.id),
            "amount_paise": amount,
            "next_minimum_paise": next_bid_paise(auction),
            "end_at": auction.end_at.isoformat(),
            "extension_count": auction.extension_count,
            "replayed": False,
        }
        db.add(
            IdempotencyRecord(
                actor_id=user.id,
                operation="place_bid",
                key=key,
                request_hash=request_hash,
                response_body=result,
            )
        )
        _outbox(
            db,
            "auction.bid_placed",
            auction.id,
            {
                "bid_id": str(bid.id),
                "amount_paise": amount,
                "end_at": auction.end_at.isoformat(),
                "extension_count": auction.extension_count,
                "extended": auction.end_at > previous_end_at,
            },
        )
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def close_due_auctions(db: Session, limit: int = 100) -> int:
    now = now_utc()
    auctions = db.scalars(
        select(Auction)
        .where(Auction.status == AuctionStatus.ACTIVE, Auction.visibility != "hidden", Auction.end_at <= now)
        .order_by(Auction.end_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    for auction in auctions:
        auction.status = AuctionStatus.ENDED
        _outbox(db, "auction.ended", auction.id, {"auction_id": str(auction.id)})
        reserve_met = (
            auction.reserve_price_paise is None
            or (auction.current_bid_paise or 0) >= auction.reserve_price_paise
        )
        if auction.visibility == "visible" and auction.leading_bidder_id and reserve_met:
            order = Order(
                id=uuid.uuid4(),
                auction_id=auction.id,
                buyer_id=auction.leading_bidder_id,
                seller_id=auction.seller_id,
                item_price_paise=auction.current_bid_paise,
                shipping_paise=auction.shipping_paise,
                platform_fee_paise=0,
                tax_paise=0,
                total_paise=auction.current_bid_paise + auction.shipping_paise,
                status=OrderStatus.AWAITING_PAYMENT,
                payment_deadline=now + timedelta(hours=48),
            )
            db.add(order)
            db.add(OrderClaim(order_id=order.id, user_id=order.buyer_id))
            try:
                from crowd.ml import score_payment_completion_risk
                risk = score_payment_completion_risk(db, buyer_id=order.buyer_id, order_total_paise=order.total_paise)
                if risk["risk_level"] in {"medium", "high"}:
                    db.add(AuditLog(actor_id=order.buyer_id, action="risk.payment_completion", entity_type="order", entity_id=order.id, metadata_json={"score": risk["risk_score"], "reasons": risk["reasons"][:5]}))
            except Exception:  # noqa: BLE001,S110 - advisory only
                pass
    db.commit()
    return len(auctions)


def queue_payment_reminders(db: Session, limit: int = 100) -> int:
    """Queue deterministic payment reminders for awaiting-payment orders.

    Uses outbox event IDs so reminders are idempotent across worker retries.
    Risk scoring is advisory and only affects reminder timing.
    """
    now = now_utc()
    orders = db.scalars(
        select(Order)
        .where(Order.status == OrderStatus.AWAITING_PAYMENT, Order.payment_deadline > now)
        .order_by(Order.payment_deadline.asc())
        .limit(limit)
    ).all()
    created = 0
    for order in orders:
        remaining = order.payment_deadline - now
        # Default reminder at 6h remaining; high-risk gets earlier reminder at 24h.
        reminder_kind = None
        if remaining <= timedelta(hours=6):
            reminder_kind = "6h"
        elif remaining <= timedelta(hours=24):
            try:
                from crowd.ml import score_payment_completion_risk
                risk = score_payment_completion_risk(db, buyer_id=order.buyer_id, order_total_paise=order.total_paise)
            except Exception:  # noqa: BLE001 - advisory only
                risk = {"risk_level": "low"}
            if risk.get("risk_level") == "high":
                reminder_kind = "24h"
        if not reminder_kind:
            continue
        event_id = uuid.uuid5(uuid.NAMESPACE_URL, f"crowd:payment-reminder:{order.id}:{reminder_kind}:{order.payment_deadline.isoformat()}")
        result = db.scalar(
            insert(OutboxEvent)
            .values(
                id=event_id,
                topic="order.payment_reminder",
                aggregate_id=order.id,
                payload={"order_id": str(order.id), "buyer_id": str(order.buyer_id), "reminder": reminder_kind},
            )
            .on_conflict_do_nothing(index_elements=["id"])
            .returning(OutboxEvent.id)
        )
        created += result is not None
    db.commit()
    return created


def expire_unpaid_orders(db: Session, limit: int = 100) -> int:
    now = now_utc()
    orders = db.scalars(
        select(Order)
        .where(Order.status == OrderStatus.AWAITING_PAYMENT, Order.payment_deadline <= now)
        .order_by(Order.payment_deadline)
        .limit(limit)
        .with_for_update(skip_locked=True)
    ).all()
    for order in orders:
        auction = db.scalar(select(Auction).where(Auction.id == order.auction_id).with_for_update())
        prior_claim = exists(
            select(OrderClaim.order_id).where(
                OrderClaim.order_id == order.id, OrderClaim.user_id == Bid.bidder_id
            )
        )
        next_bid = db.scalar(
            select(Bid)
            .where(
                Bid.auction_id == order.auction_id,
                Bid.amount_paise >= (auction.reserve_price_paise or 0),
                ~prior_claim,
            )
            .order_by(Bid.amount_paise.desc(), Bid.created_at.asc())
            .limit(1)
        )
        if next_bid:
            order.buyer_id = next_bid.bidder_id
            db.add(OrderClaim(order_id=order.id, user_id=next_bid.bidder_id))
            order.item_price_paise = next_bid.amount_paise
            order.total_paise = (
                order.item_price_paise
                + order.shipping_paise
                + order.platform_fee_paise
                + order.tax_paise
            )
            order.payment_deadline = now + timedelta(hours=48)
            order.shipping_name = order.shipping_phone_e164 = order.shipping_address = None
            order.shipping_city = order.shipping_pincode = None
            _outbox(
                db,
                "order.offered_to_next_bidder",
                order.id,
                {"order_id": str(order.id), "buyer_id": str(order.buyer_id)},
            )
        else:
            order.status = OrderStatus.CANCELLED
            _outbox(db, "order.payment_expired", order.id, {"order_id": str(order.id)})
    db.commit()
    return len(orders)
