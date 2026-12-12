"""Listing reports and appeals. Keep transaction records immutable."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from crowd.database import get_db
from crowd.models import Auction, AuctionStatus, AuditLog, ListingCase, Notification, User
from crowd.security import current_user

router = APIRouter(prefix="/v1", tags=["moderation"])


class Report(BaseModel):
    reason: Literal["counterfeit", "prohibited", "misleading", "unsafe", "other"]
    evidence: str = Field(min_length=10, max_length=1000)


class Appeal(BaseModel):
    explanation: str = Field(min_length=10, max_length=1000)


class Decision(BaseModel):
    action: Literal["dismiss", "hide", "remove", "restore", "uphold"]
    reason: Literal[
        "insufficient_evidence", "policy_violation", "seller_correction", "confirmed_abuse"
    ]


def moderator(user: User = Depends(current_user)):
    if not user.is_moderator:
        raise HTTPException(403, "Moderator required")
    return user


def audit(db, actor, case, action):
    db.add(
        AuditLog(
            actor_id=actor.id,
            action="listing." + action,
            entity_type="listing_case",
            entity_id=case.id,
            metadata_json={"reason": case.reason, "resolution": case.resolution},
        )
    )
    db.commit()
    return {"id": case.id, "status": case.status}


@router.post("/auctions/{auction_id}/reports", status_code=201)
def report(
    auction_id: uuid.UUID,
    data: Report,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    lot = db.get(Auction, auction_id, with_for_update=True)
    if not lot or lot.visibility != "visible" or lot.status != AuctionStatus.ACTIVE:
        raise HTTPException(404, "Active auction not found")
    if user.id == lot.seller_id:
        raise HTTPException(403, "Cannot report own listing")
    if db.scalar(
        select(ListingCase.id).where(
            ListingCase.auction_id == auction_id,
            ListingCase.status.in_(["open", "appealed", "hide", "remove", "uphold"]),
        )
    ):
        raise HTTPException(409, "Listing already under review")
    case = ListingCase(
        id=uuid.uuid4(),
        auction_id=auction_id,
        reporter_id=user.id,
        reason=data.reason,
        evidence=data.evidence,
        status="open",
    )
    db.add(case)
    return audit(db, user, case, "reported")


@router.get("/me/listing-cases")
def mine(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(ListingCase)
        .join(Auction)
        .where((ListingCase.reporter_id == user.id) | (Auction.seller_id == user.id))
        .order_by(ListingCase.created_at.desc())
        .limit(100)
    )
    return {
        "items": [
            {
                "id": c.id,
                "auction_id": c.auction_id,
                "status": c.status,
                "reason": c.reason,
                "resolution": c.resolution,
            }
            for c in rows
        ]
    }


@router.get("/moderation/listings")
def queue(user: User = Depends(moderator), db: Session = Depends(get_db), offset: int = 0):
    rows = db.scalars(
        select(ListingCase)
        .where(ListingCase.status.in_(["open", "appealed", "hide"]))
        .order_by(ListingCase.created_at)
        .offset(max(0, offset))
        .limit(50)
    )
    return {"items": list(rows)}


@router.post("/listing-cases/{case_id}/appeal")
def appeal(
    case_id: uuid.UUID,
    data: Appeal,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    case = db.get(ListingCase, case_id, with_for_update=True)
    if not case or db.get(Auction, case.auction_id).seller_id != user.id:
        raise HTTPException(404, "Case not found")
    if case.status not in {"hide", "remove"} or case.appeal:
        raise HTTPException(409, "Appeal unavailable")
    case.appeal = data.explanation
    case.status = "appealed"
    return audit(db, user, case, "appealed")


@router.post("/moderation/listings/{case_id}")
def decide(
    case_id: uuid.UUID,
    data: Decision,
    user: User = Depends(moderator),
    db: Session = Depends(get_db),
):
    case = db.get(ListingCase, case_id, with_for_update=True)
    if not case:
        raise HTTPException(404, "Case not found")
    lot = db.get(Auction, case.auction_id, with_for_update=True)
    if user.id in (lot.seller_id, case.reporter_id) or (
        case.status == "appealed" and case.reviewer_id == user.id
    ):
        raise HTTPException(403, "Independent moderator required")
    valid = {
        "open": {"dismiss", "hide", "remove"},
        "hide": {"restore", "remove"},
        "appealed": {"restore", "uphold"},
    }
    if data.action not in valid.get(case.status, set()):
        raise HTTPException(409, "Decision unavailable")
    if data.action == "hide":
        lot.visibility = "hidden"
    elif data.action in {"remove", "uphold"}:
        lot.visibility = "removed"
    elif data.action == "restore":
        lot.visibility = "visible"
    case.status = data.action
    case.resolution = data.reason
    case.reviewer_id = user.id
    db.add(
        Notification(
            event_id=uuid.uuid4(),
            user_id=lot.seller_id,
            category="security",
            title="Listing review",
            body=f"Auction {lot.id} · {case.status} · {case.resolution}",
            required=True,
        )
    )
    return audit(db, user, case, data.action)
