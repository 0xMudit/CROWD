"""Self-service privacy requests and reviewable account erasure."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from crowd.adjudication import moderator
from crowd.database import get_db
from crowd.models import (
    Auction,
    AuctionStatus,
    AuditLog,
    Bid,
    DiscoveryConsent,
    NotificationPreference,
    Order,
    OrderStatus,
    PushDevice,
    User,
    UserEvent,
    VerificationChallenge,
    Watchlist,
)
from crowd.security import current_user, verify_password

router = APIRouter(tags=["privacy"])


class Confirm(BaseModel):
    password: str = Field(min_length=1, max_length=128)


def record(db, user, action, request_id):
    db.add(AuditLog(actor_id=user.id, action=action, entity_type="privacy", entity_id=request_id))


def verify(data, user):
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(403, "Reauthentication required")


@router.post("/v1/me/export")
def export(
    data: Confirm,
    response: Response,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    verify(data, user)
    response.headers["Cache-Control"] = "no-store"
    export_id = uuid.uuid4()
    record(db, user, "exported", export_id)
    result = {
        "id": export_id,
        "account": {
            k: getattr(user, k)
            for k in [
                "id",
                "email",
                "phone_e164",
                "display_name",
                "city",
                "pincode",
                "created_at",
                "is_seller_verified",
            ]
        },
        "discovery_experiment": db.get(DiscoveryConsent, user.id),
        "discovery_enabled": db.get(DiscoveryConsent, user.id) is not None,
        "discovery_events": list(db.scalars(select(UserEvent).where(UserEvent.user_id == user.id))),
        "listings": list(db.scalars(select(Auction).where(Auction.seller_id == user.id))),
        "bids": list(db.scalars(select(Bid).where(Bid.bidder_id == user.id))),
        "saved": list(db.scalars(select(Watchlist.auction_id).where(Watchlist.user_id == user.id))),
        "preferences": list(
            db.scalars(
                select(NotificationPreference).where(NotificationPreference.user_id == user.id)
            )
        ),
        "purchases": list(db.scalars(select(Order).where(Order.buyer_id == user.id))),
        "sales": [
            {"id": o.id, "total_paise": o.total_paise, "status": o.status}
            for o in db.scalars(select(Order).where(Order.seller_id == user.id))
        ],
    }
    db.commit()
    return result


def pending(db):
    resolved = select(AuditLog.entity_id).where(
        AuditLog.entity_type == "privacy", AuditLog.action.in_(["erased", "withdrawn"])
    )
    return select(AuditLog).where(
        AuditLog.entity_type == "privacy",
        AuditLog.action == "requested",
        AuditLog.entity_id.not_in(resolved),
    )


@router.get("/v1/me/privacy")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {
        "items": list(
            db.scalars(
                select(AuditLog)
                .where(AuditLog.entity_type == "privacy", AuditLog.actor_id == user.id)
                .order_by(AuditLog.created_at.desc())
                .limit(50)
            )
        )
    }


@router.post("/v1/me/deletion/{choice}")
def request_deletion(
    choice: Literal["request", "withdraw"],
    data: Confirm,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    user = db.scalar(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    verify(data, user)
    existing = db.scalar(pending(db).where(AuditLog.actor_id == user.id))
    if choice == "withdraw":
        if not existing:
            raise HTTPException(409, "No open request")
        record(db, user, "withdrawn", existing.entity_id)
        db.commit()
        return {"status": "withdrawn"}
    key = existing.entity_id if existing else uuid.uuid4()
    if not existing:
        record(db, user, "requested", key)
        db.commit()
    return {"id": key, "status": "requested"}


@router.get("/v1/moderation/deletions")
def inbox(actor: User = Depends(moderator), db: Session = Depends(get_db)):
    return {"items": list(db.scalars(pending(db).order_by(AuditLog.created_at).limit(100)))}


@router.post("/v1/moderation/deletions/{key}")
def erase(key: uuid.UUID, actor: User = Depends(moderator), db: Session = Depends(get_db)):
    req = db.scalar(pending(db).where(AuditLog.entity_id == key))
    if not req or req.actor_id == actor.id:
        raise HTTPException(409, "Independent review of an open request required")
    user = db.get(User, req.actor_id, with_for_update=True)
    if not user or not db.scalar(pending(db).where(AuditLog.entity_id == key)):
        raise HTTPException(409, "Request no longer active")
    active = db.scalar(
        select(Auction.id).where(
            Auction.status == AuctionStatus.ACTIVE,
            (Auction.seller_id == user.id) | (Auction.leading_bidder_id == user.id),
        )
    )
    orders = db.scalar(
        select(Order.id).where(
            ((Order.buyer_id == user.id) | (Order.seller_id == user.id)),
            Order.status.in_([OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID, OrderStatus.SHIPPED]),
        )
    )
    if active or orders:
        raise HTTPException(409, "Resolve active sales, winning bids or orders before erasure")
    for model in (
        DiscoveryConsent,
        UserEvent,
        PushDevice,
        VerificationChallenge,
        Watchlist,
        NotificationPreference,
    ):
        db.execute(delete(model).where(model.user_id == user.id))
    db.execute(
        update(Order)
        .where(Order.buyer_id == user.id)
        .values(
            shipping_name=None,
            shipping_phone_e164=None,
            shipping_address=None,
            shipping_city=None,
            shipping_pincode=None,
        )
    )
    user.email = f"deleted-{user.id.hex}@example.invalid"
    user.display_name = "Former member"
    user.city = user.phone_e164 = user.pincode = None
    user.password_hash = "disabled"
    user.is_active = user.is_seller_verified = False
    user.email_verified_at = user.phone_verified_at = None
    record(db, actor, "erased", key)
    db.commit()
    return {"status": "erased"}
