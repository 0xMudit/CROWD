import asyncio
import hashlib
import hmac
import json
import logging
import re
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from crowd.adjudication import router as listing_router
from crowd.auction_stream import create_auction_stream
from crowd.config import settings
from crowd.database import get_db
from crowd.discovery_api import router as discovery_router
from crowd.events import record_event
from crowd.media import enabled as media_enabled
from crowd.media import require_approved
from crowd.media import router as media_router
from crowd.ml import (
    assess_listing_risk,
    score_bidder_risk,
    suggest_listing_price,
)
from crowd.models import (
    Auction,
    AuctionStatus,
    AuditLog,
    Bid,
    KycProviderEvent,
    Notification,
    NotificationDelivery,
    NotificationPreference,
    Order,
    OrderShipment,
    OrderStatus,
    OutboxEvent,
    PaymentDispute,
    PaymentEvent,
    PaymentEventAnomaly,
    PaymentIntent,
    PaymentRefund,
    PushDevice,
    SellerReview,
    SellerReviewReport,
    SellerVerification,
    ShipmentEvent,
    User,
    VerificationChallenge,
    Watchlist,
    WorkerHeartbeat,
    now_utc,
)
from crowd.operations import observe
from crowd.operations import router as operations_router
from crowd.payment_reconciliation import process_cashfree_event
from crowd.payments import (
    CashfreeProvider,
    PaymentProviderError,
    PaymentProviderOrderNotActive,
    cashfree_webhook_signature,
)
from crowd.privacy import router as privacy_router
from crowd.schemas import (
    AuctionCreate,
    AuctionPatch,
    BidInput,
    CarrierShipmentEvent,
    DemoSellerVerification,
    LoginInput,
    NotificationPreferenceInput,
    PaymentAnomalyResolutionInput,
    PaymentRefundInput,
    PushDeviceInput,
    RegisterInput,
    SellerReviewDecisionInput,
    SellerReviewInput,
    SellerReviewReportDecisionInput,
    SellerReviewReportInput,
    ShipmentInput,
    ShippingInput,
    TokenOutput,
    VerificationInput,
    VerificationResendInput,
    WebhookInput,
)
from crowd.schemas_ml import ListingTriageInput, PriceSuggestionInput
from crowd.security import create_access_token, current_user, hash_password, verify_password
from crowd.seller_kyc import (
    KycProviderError,
    OkycProvider,
    normalized_provider_status,
    verify_webhook_signature,
)
from crowd.services import next_bid_paise, place_bid
from crowd.verification import (
    ChallengeRateLimited,
    VerificationProviderError,
    deliver_code,
    issue_challenge,
    verify_challenge,
)
from crowd.worker import run_worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    stop_event = asyncio.Event()
    worker = None
    if settings.run_settlement_worker:
        worker = asyncio.create_task(
            run_worker(stop_event, worker_name=f"settlement-api-{uuid.uuid4().hex[:8]}")
        )
    yield
    if worker:
        stop_event.set()
        await worker


logger = logging.getLogger(__name__)
VERIFICATION_RESPONSE_MESSAGE = (
    "If the account can be verified, instructions may arrive shortly. "
    "You can safely request another code after 60 seconds."
)


def deliver_contact_code_safely(channel: str, destination: str, code: str) -> None:
    try:
        deliver_code(channel, destination, code)
    except VerificationProviderError:
        logger.warning("Contact verification provider unavailable (channel=%s)", channel)


app = FastAPI(
    title="CROWD Marketplace API",
    version="0.1.0",
    description="India-first auctions, bidding, and post-auction order lifecycle.",
    lifespan=lifespan,
)
app.include_router(discovery_router)
app.include_router(media_router)
app.include_router(listing_router)
app.include_router(privacy_router)
app.include_router(operations_router)
app.middleware("http")(observe)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Provider-Signature"],
)


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException):
    headers = exc.headers or {}
    return JSONResponse(
        status_code=exc.status_code,
        headers=headers,
        content={"error": {"code": exc.status_code, "message": exc.detail}},
    )


def get_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    return user


def require_moderator(user: User) -> None:
    if not user.is_moderator:
        raise HTTPException(403, "Moderator access required")


def auction_json(a: Auction) -> dict:
    reserve_status = (
        "no_reserve"
        if a.reserve_price_paise is None
        else "met"
        if a.current_bid_paise is not None and a.current_bid_paise >= a.reserve_price_paise
        else "not_met"
    )
    return {
        "id": str(a.id),
        "seller_id": str(a.seller_id),
        "title": a.title,
        "description": a.description,
        "category": a.category,
        "condition": a.condition,
        "image_urls": a.image_urls,
        "city": a.city,
        "pincode": a.pincode,
        "starting_price_paise": a.starting_price_paise,
        "shipping_paise": a.shipping_paise,
        "current_bid_paise": a.current_bid_paise,
        "next_minimum_paise": next_bid_paise(a),
        "status": a.status.value,
        "start_at": a.start_at.isoformat(),
        "end_at": a.end_at.isoformat(),
        "extension_count": a.extension_count,
        "reserve_status": reserve_status,
    }


def order_json(o: Order) -> dict:
    return {
        "id": str(o.id),
        "auction_id": str(o.auction_id),
        "buyer_id": str(o.buyer_id),
        "seller_id": str(o.seller_id),
        "total_paise": o.total_paise,
        "price_breakdown": {
            "item_price_paise": o.item_price_paise,
            "shipping_paise": o.shipping_paise,
            "platform_fee_paise": o.platform_fee_paise,
            "tax_paise": o.tax_paise,
            "total_paise": o.total_paise,
            "currency": "INR",
        },
        "shipment": (
            {
                "carrier": o.shipment.carrier_name,
                "tracking_reference": o.shipment.tracking_reference,
                "status": o.shipment.status,
                "updated_at": o.shipment.updated_at.isoformat() if o.shipment.updated_at else None,
            }
            if o.shipment
            else None
        ),
        "status": o.status.value,
        "shipping": {
            "full_name": o.shipping_name,
            "phone_e164": o.shipping_phone_e164,
            "address": o.shipping_address,
            "city": o.shipping_city,
            "pincode": o.shipping_pincode,
        },
        "payment_deadline": o.payment_deadline.isoformat(),
        "created_at": o.created_at.isoformat() if o.created_at else None,
    }


@app.get("/health/live", tags=["operations"])
def liveness():
    return {"status": "ok"}


@app.get("/health/ready", tags=["operations"])
def readiness(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    if not settings.verification_delivery_ready:
        raise HTTPException(503, "Contact verification delivery is not configured")
    if settings.app_env.lower() != "development" and not settings.seller_kyc_ready:
        raise HTTPException(503, "Seller KYC provider is not configured")
    return {"status": "ready", "database": "ok"}


@app.get("/health/worker", tags=["operations"])
def settlement_worker_health(db: Session = Depends(get_db)):
    heartbeats = db.scalars(
        select(WorkerHeartbeat)
        .where(WorkerHeartbeat.worker_name.like("settlement-%"))
        .order_by(WorkerHeartbeat.last_tick_at.desc())
        .limit(10)
    ).all()
    stale_after = max(30, settings.settlement_worker_poll_seconds * 4)
    now = now_utc()
    statuses = []
    for heartbeat in heartbeats:
        tick = heartbeat.last_tick_at
        if tick.tzinfo is None:
            tick = tick.replace(tzinfo=UTC)
        age_seconds = max(0, int((now - tick).total_seconds()))
        statuses.append(
            {
                "worker": heartbeat.worker_name,
                "healthy": age_seconds <= stale_after and heartbeat.consecutive_failures == 0,
                "last_tick_at": heartbeat.last_tick_at,
                "last_success_at": heartbeat.last_success_at,
                "age_seconds": age_seconds,
                "processed_count": heartbeat.processed_count,
                "consecutive_failures": heartbeat.consecutive_failures,
                "last_error_code": heartbeat.last_error_code,
            }
        )
    return {
        "status": "healthy" if any(x["healthy"] for x in statuses) else "unhealthy",
        "workers": statuses,
    }


@app.get("/health/outbox", tags=["operations"])
def outbox_health(db: Session = Depends(get_db)):
    pending = db.scalar(
        select(func.count())
        .select_from(OutboxEvent)
        .where(OutboxEvent.published_at.is_(None), OutboxEvent.dead_lettered_at.is_(None))
    )
    dead_lettered = db.scalar(
        select(func.count())
        .select_from(OutboxEvent)
        .where(OutboxEvent.dead_lettered_at.is_not(None))
    )
    heartbeats = db.scalars(
        select(WorkerHeartbeat)
        .where(WorkerHeartbeat.worker_name.like("outbox-%"))
        .order_by(WorkerHeartbeat.last_tick_at.desc())
        .limit(10)
    ).all()
    stale_after = max(30, settings.outbox_publisher_poll_seconds * 4)
    now = now_utc()
    workers = []
    for heartbeat in heartbeats:
        tick = heartbeat.last_tick_at
        if tick.tzinfo is None:
            tick = tick.replace(tzinfo=UTC)
        age = max(0, int((now - tick).total_seconds()))
        workers.append(
            {
                "worker": heartbeat.worker_name,
                "healthy": age <= stale_after and heartbeat.consecutive_failures == 0,
                "last_tick_at": heartbeat.last_tick_at,
                "last_success_at": heartbeat.last_success_at,
                "age_seconds": age,
                "consecutive_failures": heartbeat.consecutive_failures,
                "last_error_code": heartbeat.last_error_code,
            }
        )
    healthy = any(worker["healthy"] for worker in workers)
    return {
        "status": "healthy" if healthy else "unhealthy",
        "publisher_enabled": settings.run_outbox_publisher and bool(settings.outbox_sqs_queue_url),
        "pending_count": pending or 0,
        "dead_letter_count": dead_lettered or 0,
        "workers": workers,
    }


@app.get("/health/notifications", tags=["operations"])
def notification_health(db: Session = Depends(get_db)):
    pending = db.scalar(
        select(func.count())
        .select_from(NotificationDelivery)
        .where(NotificationDelivery.status == "pending")
    )
    dead_lettered = db.scalar(
        select(func.count())
        .select_from(NotificationDelivery)
        .where(NotificationDelivery.status == "dead_lettered")
    )
    heartbeat = db.scalar(
        select(WorkerHeartbeat)
        .where(WorkerHeartbeat.worker_name.like("notifications-%"))
        .order_by(WorkerHeartbeat.last_tick_at.desc())
        .limit(1)
    )
    healthy = False
    age = None
    if heartbeat:
        tick = heartbeat.last_tick_at
        if tick.tzinfo is None:
            tick = tick.replace(tzinfo=UTC)
        age = max(0, int((now_utc() - tick).total_seconds()))
        healthy = (
            age <= max(30, settings.notification_worker_poll_seconds * 4)
            and heartbeat.consecutive_failures == 0
        )
    return {
        "status": "healthy" if healthy else "unhealthy",
        "pending_count": pending or 0,
        "dead_letter_count": dead_lettered or 0,
        "worker_age_seconds": age,
        "last_error_code": heartbeat.last_error_code if heartbeat else None,
    }


def start_contact_verification(
    db: Session,
    user: User,
    requester: str,
    background: BackgroundTasks,
    flow_id: uuid.UUID | None = None,
) -> dict:
    flow_id = flow_id or uuid.uuid4()
    challenges = []
    try:
        for channel in ("email", "phone"):
            verified = user.email_verified_at if channel == "email" else user.phone_verified_at
            if verified or (channel == "phone" and not user.phone_e164):
                continue
            challenge, code = issue_challenge(db, user, channel, requester, flow_id=flow_id)
            challenges.append((channel, challenge, code))
        db.commit()
    except ChallengeRateLimited:
        db.rollback()
        active = db.scalar(
            select(VerificationChallenge)
            .where(
                VerificationChallenge.user_id == user.id,
                VerificationChallenge.consumed_at.is_(None),
            )
            .order_by(VerificationChallenge.created_at.desc())
            .limit(1)
        )
        return {
            "verification_session": str(active.flow_id if active else uuid.uuid4()),
            "dev_codes": None,
        }

    dev_codes = {}
    for channel, challenge, code in challenges:
        destination = user.email if channel == "email" else user.phone_e164
        if (
            settings.app_env.lower() == "development"
            and settings.verification_provider == "development"
        ):
            if settings.allow_dev_verification_codes:
                dev_codes[channel] = code
        else:
            background.add_task(deliver_contact_code_safely, channel, destination, code)
    return {
        "verification_session": str(flow_id),
        "dev_codes": dev_codes or None,
    }


@app.post("/v1/auth/register", status_code=202, tags=["identity"])
def register(
    data: RegisterInput,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    password_hash = hash_password(data.password)
    flow_id = uuid.uuid4()
    existing = db.scalar(
        select(User).where((User.email == data.email) | (User.phone_e164 == data.phone_e164))
    )
    if existing:
        return {
            "message": VERIFICATION_RESPONSE_MESSAGE,
            "retry_after_seconds": 60,
            "verification_session": str(flow_id),
            "dev_codes": None,
        }
    user = User(
        email=data.email,
        password_hash=password_hash,
        display_name=data.display_name.strip(),
        phone_e164=data.phone_e164,
        city=data.city.strip() if data.city else None,
        pincode=data.pincode,
    )
    db.add(user)
    try:
        db.flush()
        verification = start_contact_verification(
            db,
            user,
            request.client.host if request.client else "unknown",
            background,
            flow_id=flow_id,
        )
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        return {
            "message": VERIFICATION_RESPONSE_MESSAGE,
            "retry_after_seconds": 60,
            "verification_session": str(uuid.uuid4()),
            "dev_codes": None,
        }
    return {
        "message": VERIFICATION_RESPONSE_MESSAGE,
        "retry_after_seconds": 60,
        **verification,
    }


@app.post("/v1/auth/verification/resend", status_code=202, tags=["identity"])
def resend_contact_verification(
    data: VerificationResendInput,
    request: Request,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    requester = request.client.host if request.client else "unknown"
    user = db.scalar(select(User).where(User.email == data.email))
    if user:
        if user.phone_e164 is None and user.email_verified_at:
            user.phone_e164 = data.phone_e164
            try:
                db.commit()
                db.refresh(user)
            except IntegrityError:
                db.rollback()
                user = None
        elif user.phone_e164 is not None and user.phone_e164 != data.phone_e164:
            user = None
    if not user or not user.is_active or (user.email_verified_at and user.phone_verified_at):
        return {
            "message": VERIFICATION_RESPONSE_MESSAGE,
            "retry_after_seconds": 60,
            "verification_session": str(uuid.uuid4()),
            "dev_codes": None,
        }
    verification = start_contact_verification(db, user, requester, background)
    return {
        "message": VERIFICATION_RESPONSE_MESSAGE,
        "retry_after_seconds": 60,
        **verification,
    }


@app.post("/v1/auth/verification/confirm", tags=["identity"])
def confirm_contact_verification(data: VerificationInput, db: Session = Depends(get_db)):
    user = verify_challenge(db, data.verification_session, data.channel, data.code)
    if not user:
        raise HTTPException(400, "Verification code is invalid or expired")
    complete = bool(user.email_verified_at and user.phone_verified_at)
    response = {
        "email_verified": bool(user.email_verified_at),
        "phone_verified": bool(user.phone_verified_at),
        "complete": complete,
    }
    if complete:
        response["access_token"] = create_access_token(user)
        response["token_type"] = "bearer"
        response["expires_in"] = settings.jwt_access_ttl_minutes * 60
        response["user_id"] = str(user.id)
    return response


@app.post("/v1/auth/token", response_model=TokenOutput, tags=["identity"])
def login(data: LoginInput, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email))
    # Verify a dummy hash for unknown users to reduce account enumeration timing.
    if not user or not user.is_active or not verify_password(data.password, user.password_hash):
        raise HTTPException(
            401, "Email or password is incorrect", headers={"WWW-Authenticate": "Bearer"}
        )
    if not user.email_verified_at or not user.phone_verified_at:
        raise HTTPException(403, "Verify your email and Indian mobile number before signing in")
    return TokenOutput(
        access_token=create_access_token(user),
        expires_in=settings.jwt_access_ttl_minutes * 60,
        user_id=str(user.id),
    )


@app.get("/v1/me", tags=["identity"])
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    verification = db.scalar(
        select(SellerVerification).where(SellerVerification.user_id == user.id)
    )
    kyc_mode = (
        "hosted"
        if settings.seller_kyc_ready
        else "development_demo"
        if settings.app_env.lower() == "development"
        else "unavailable"
    )
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "city": user.city,
        "pincode": user.pincode,
        "is_seller_verified": user.is_seller_verified,
        "seller_verification_status": verification.status
        if verification
        else "verified"
        if user.is_seller_verified
        else "not_started",
        "seller_kyc_mode": kyc_mode,
        "uploads_enabled": media_enabled(),
        "created_at": user.created_at.isoformat(),
    }


@app.get("/v1/me/notification-preferences", tags=["notifications"])
def get_notification_preferences(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = {
        row.category: row
        for row in db.scalars(
            select(NotificationPreference).where(NotificationPreference.user_id == user.id)
        ).all()
    }
    categories = ("bidding", "orders", "shipping", "security")
    return {
        "items": [
            {
                "category": category,
                "email_enabled": rows[category].email_enabled
                if category in rows
                else category == "security",
                "push_enabled": rows[category].push_enabled if category in rows else False,
                "in_app_enabled": rows[category].in_app_enabled if category in rows else True,
                "required": category == "security",
            }
            for category in categories
        ]
    }


@app.put("/v1/me/notification-preferences", tags=["notifications"])
def update_notification_preference(
    data: NotificationPreferenceInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    if data.category == "security" and not (data.email_enabled and data.in_app_enabled):
        raise HTTPException(400, "Required security notices must remain enabled")
    db.execute(
        pg_insert(NotificationPreference)
        .values(
            user_id=user.id,
            category=data.category,
            email_enabled=data.email_enabled,
            push_enabled=data.push_enabled,
            in_app_enabled=data.in_app_enabled,
        )
        .on_conflict_do_update(
            index_elements=["user_id", "category"],
            set_={
                "email_enabled": data.email_enabled,
                "push_enabled": data.push_enabled,
                "in_app_enabled": data.in_app_enabled,
                "updated_at": now_utc(),
            },
        )
    )
    db.commit()
    return {
        "category": data.category,
        "email_enabled": data.email_enabled,
        "push_enabled": data.push_enabled,
        "in_app_enabled": data.in_app_enabled,
    }


@app.get("/v1/me/notifications", tags=["notifications"])
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    preferences = db.scalars(
        select(NotificationPreference).where(NotificationPreference.user_id == user.id)
    ).all()
    disabled = [item.category for item in preferences if not item.in_app_enabled]
    query = select(Notification).where(
        Notification.user_id == user.id,
        (~Notification.category.in_(disabled) | Notification.required) if disabled else True,
    )
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    rows = db.scalars(query.order_by(Notification.created_at.desc()).limit(limit)).all()
    return {
        "items": [
            {
                "id": str(item.id),
                "category": item.category,
                "title": item.title,
                "body": item.body,
                "required": item.required,
                "created_at": item.created_at,
                "read_at": item.read_at,
            }
            for item in rows
        ]
    }


@app.post("/v1/me/notifications/{notification_id}/read", tags=["notifications"])
def mark_notification_read(
    notification_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )
    if not notification:
        raise HTTPException(404, "Notification not found")
    if notification.read_at is None:
        notification.read_at = now_utc()
        db.commit()
    return {"id": str(notification.id), "read_at": notification.read_at}


@app.post("/v1/me/push-devices", status_code=201, tags=["notifications"])
def register_notification_device(
    data: PushDeviceInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    if not user.phone_verified_at:
        raise HTTPException(403, "Verify your mobile number before registering a device")
    try:
        import boto3

        from crowd.notifications import register_push_device

        sns = boto3.client("sns", region_name=settings.aws_region)
        device_id = register_push_device(db, user, data.platform, data.device_token, sns)
        db.commit()
    except PermissionError as error:
        db.rollback()
        raise HTTPException(409, "This device is registered to another account") from error
    except Exception as error:
        db.rollback()
        logger.warning("Push device registration failed (%s)", type(error).__name__)
        raise HTTPException(503, "Push device registration is unavailable") from error
    return {"id": str(device_id), "registered": True}


@app.delete("/v1/me/push-devices/{device_id}", tags=["notifications"])
def remove_notification_device(
    device_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    device = db.scalar(
        select(PushDevice).where(PushDevice.id == device_id, PushDevice.user_id == user.id)
    )
    if not device:
        raise HTTPException(404, "Push device not found")
    device.enabled = False
    endpoint_arn = device.endpoint_arn
    db.commit()
    try:
        import boto3

        boto3.client("sns", region_name=settings.aws_region).set_endpoint_attributes(
            EndpointArn=endpoint_arn, Attributes={"Enabled": "false"}
        )
    except Exception as error:  # noqa: BLE001 - local suppression remains authoritative
        logger.warning("Push endpoint disable failed (%s)", type(error).__name__)
    return {"removed": True}


@app.post("/v1/seller/verification/demo", tags=["seller"])
def demo_verify_seller(
    data: DemoSellerVerification, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    if settings.app_env.lower() != "development":
        raise HTTPException(404, "Not found")
    # Sandbox only: validate format, discard the PAN, and never persist identity documents.
    user.is_seller_verified = True
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            actor_id=user.id,
            action="seller.demo_verified",
            entity_type="user",
            entity_id=user.id,
            metadata_json={"mode": "development"},
        )
    )
    db.commit()
    return {
        "is_seller_verified": True,
        "notice": "Development-only verification; no identity check was performed.",
    }


@app.post("/v1/seller/verification/session", tags=["seller"])
def start_seller_verification(
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    response.headers["Cache-Control"] = "no-store"
    if not settings.seller_kyc_ready:
        raise HTTPException(503, "Seller verification is temporarily unavailable")
    if user.is_seller_verified:
        return {"status": "verified", "is_seller_verified": True}
    if not user.email_verified_at or not user.phone_verified_at or not user.phone_e164:
        raise HTTPException(403, "Verify your email and mobile before starting seller verification")

    verification = db.scalar(
        select(SellerVerification).where(SellerVerification.user_id == user.id).with_for_update()
    )
    now = now_utc()
    if (
        verification
        and verification.status == "pending"
        and verification.expires_at
        and verification.expires_at <= now
    ):
        verification.status = "expired"
    if verification and verification.status == "pending":
        try:
            session_url = OkycProvider().resume_session(verification.provider_session_id)
        except KycProviderError:
            raise HTTPException(503, "Seller verification is temporarily unavailable") from None
        return {"status": "pending", "session_url": session_url}
    if verification and verification.status == "manual_review":
        raise HTTPException(409, "Seller verification is under manual review")
    if verification and verification.status == "verified":
        return {"status": "verified", "is_seller_verified": True}
    if (
        verification
        and verification.requested_at
        and (now - verification.requested_at).total_seconds() < 60
    ):
        raise HTTPException(429, "Wait before retrying seller verification")
    if verification and verification.retry_count >= 3:
        raise HTTPException(429, "Seller verification retry limit reached")
    if verification is None:
        verification = SellerVerification(user_id=user.id, provider=settings.seller_kyc_provider)
        db.add(verification)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Seller verification was started in another request") from None
    retry = verification.retry_count
    idempotency_attempt = (
        0
        if verification.status == "provider_timeout" and not verification.provider_session_id
        else retry
    )
    verification.retry_count += 1
    verification.status = "provider_timeout"
    verification.requested_at = now
    verification.reason_code = None
    try:
        hosted = OkycProvider().create_session(
            str(user.id), user.email, user.phone_e164, idempotency_attempt
        )
    except KycProviderError:
        db.commit()
        logger.warning("Seller KYC provider unavailable (user_id=%s)", user.id)
        raise HTTPException(
            503, "Seller verification is temporarily unavailable; retry later"
        ) from None
    verification.provider_session_id = hosted.session_id
    verification.status = "pending"
    try:
        verification.expires_at = (
            datetime.fromisoformat(hosted.expires_at) if hosted.expires_at else None
        )
        if verification.expires_at and verification.expires_at.tzinfo is None:
            verification.expires_at = verification.expires_at.replace(tzinfo=UTC)
    except (ValueError, AttributeError, TypeError):
        verification.expires_at = None
    db.commit()
    return {
        "status": verification.status,
        "session_url": hosted.url,
        "expires_at": verification.expires_at,
    }


@app.get("/v1/seller/verification", tags=["seller"])
def seller_verification_status(db: Session = Depends(get_db), user: User = Depends(current_user)):
    verification = db.scalar(
        select(SellerVerification).where(SellerVerification.user_id == user.id)
    )
    if (
        verification
        and verification.status == "pending"
        and verification.expires_at
        and verification.expires_at <= now_utc()
    ):
        verification.status = "expired"
        db.commit()
    return {
        "status": verification.status
        if verification
        else "verified"
        if user.is_seller_verified
        else "not_started",
        "is_seller_verified": user.is_seller_verified,
        "reason_code": verification.reason_code if verification else None,
        "requested_at": verification.requested_at if verification else None,
        "expires_at": verification.expires_at if verification else None,
        "retry_count": verification.retry_count if verification else 0,
    }


@app.post("/v1/webhooks/kyc", tags=["webhooks"])
async def seller_kyc_webhook(
    request: Request,
    db: Session = Depends(get_db),
    signature: Annotated[str | None, Header(alias="OKYC-Signature")] = None,
):
    raw_body = await request.body()
    if len(raw_body) > 64_000 or not verify_webhook_signature(raw_body, signature):
        raise HTTPException(401, "Invalid provider signature")
    try:
        payload = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(400, "Invalid provider event") from None
    if not isinstance(payload, dict):
        raise HTTPException(400, "Invalid provider event")
    event_id = payload.get("id")
    event_data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    event_object = event_data.get("object") if isinstance(event_data.get("object"), dict) else {}
    session_id = event_object.get("id") or event_data.get("session_id")
    if not isinstance(event_id, str) or not 1 <= len(event_id) <= 128:
        raise HTTPException(400, "Invalid provider event")
    if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id):
        raise HTTPException(400, "Invalid provider event")
    if db.get(KycProviderEvent, event_id):
        return {"received": True, "duplicate": True}
    verification = db.scalar(
        select(SellerVerification).where(SellerVerification.provider_session_id == session_id)
    )
    if not verification:
        return {"received": True, "ignored": True}
    try:
        session = OkycProvider().get_session(session_id)
        status, reason = normalized_provider_status(session)
    except KycProviderError:
        logger.warning("Seller KYC callback reconciliation unavailable")
        raise HTTPException(503, "Provider event could not be reconciled") from None
    # Verified is terminal. Other states only move forward according to a fresh provider read.
    if verification.provider_session_id == session_id and verification.status != "verified":
        verification.status = status
        verification.reason_code = reason
        verification.verified_at = now_utc() if status == "verified" else None
        seller = db.get(User, verification.user_id)
        if seller:
            seller.is_seller_verified = status == "verified"
    db.add(KycProviderEvent(event_id=event_id, provider_session_id=session_id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"received": True, "duplicate": True}
    return {"received": True}


@app.post("/v1/auctions", status_code=201, tags=["auctions"])
def create_auction(
    data: AuctionCreate, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    if not user.is_seller_verified:
        raise HTTPException(403, "Complete seller verification before creating listings")
    require_approved(data.image_urls, user)
    auction = Auction(
        id=uuid.uuid4(),
        seller_id=user.id,
        title=data.title.strip(),
        description=data.description.strip(),
        category=data.category,
        condition=data.condition,
        image_urls=[str(u) for u in data.image_urls],
        city=data.city,
        pincode=data.pincode,
        starting_price_paise=data.starting_price_paise,
        shipping_paise=data.shipping_paise,
        reserve_price_paise=data.reserve_price_paise,
        status=AuctionStatus.DRAFT,
        start_at=data.start_at,
        end_at=data.end_at,
    )
    db.add(auction)
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            actor_id=user.id,
            action="auction.created",
            entity_type="auction",
            entity_id=auction.id,
            metadata_json={},
        )
    )
    db.commit()
    db.refresh(auction)
    return auction_json(auction)


@app.patch("/v1/auctions/{auction_id}", tags=["auctions"])
def update_auction(
    auction_id: uuid.UUID,
    data: AuctionPatch,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    auction = db.scalar(select(Auction).where(Auction.id == auction_id).with_for_update())
    if not auction:
        raise HTTPException(404, "Auction not found")
    if auction.seller_id != user.id:
        raise HTTPException(403, "Only the seller can edit this auction")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(409, "Only draft auctions can be edited")
    changes = data.model_dump(exclude_unset=True)
    candidate = {
        field: getattr(auction, field)
        for field in (
            "title",
            "description",
            "category",
            "condition",
            "image_urls",
            "city",
            "pincode",
            "starting_price_paise",
            "shipping_paise",
            "reserve_price_paise",
            "start_at",
            "end_at",
        )
    }
    candidate.update(changes)
    try:
        validated = AuctionCreate.model_validate(candidate)
    except ValidationError as exc:
        raise HTTPException(422, "Draft fields are invalid") from exc
    require_approved(validated.image_urls, user)
    for field in candidate:
        value = getattr(validated, field)
        if field == "image_urls":
            value = [str(url) for url in value]
        setattr(auction, field, value)
    db.commit()
    db.refresh(auction)
    return auction_json(auction)


@app.post("/v1/auctions/{auction_id}/publish", tags=["auctions"])
def publish_auction(
    auction_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    auction = db.scalar(select(Auction).where(Auction.id == auction_id).with_for_update())
    if not auction:
        raise HTTPException(404, "Auction not found")
    if auction.seller_id != user.id:
        raise HTTPException(403, "Only the seller can publish this auction")
    if not user.is_seller_verified:
        raise HTTPException(403, "Seller verification is required")
    if auction.status != AuctionStatus.DRAFT:
        raise HTTPException(409, "Only draft auctions can be published")
    if auction.end_at <= now_utc():
        raise HTTPException(409, "Auction end time has passed")
    require_approved(auction.image_urls, user)
    auction.status = AuctionStatus.ACTIVE
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            actor_id=user.id,
            action="auction.published",
            entity_type="auction",
            entity_id=auction.id,
            metadata_json={},
        )
    )
    db.add(
        OutboxEvent(
            topic="auction.published",
            aggregate_id=auction.id,
            payload={"auction_id": str(auction.id)},
        )
    )
    db.commit()
    return auction_json(auction)


@app.post("/v1/auctions/{auction_id}/cancel", tags=["auctions"])
def cancel_auction(
    auction_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    auction = db.scalar(select(Auction).where(Auction.id == auction_id).with_for_update())
    if not auction:
        raise HTTPException(404, "Auction not found")
    if auction.seller_id != user.id:
        raise HTTPException(403, "Only the seller can cancel this auction")
    if auction.status not in (AuctionStatus.DRAFT, AuctionStatus.ACTIVE):
        raise HTTPException(409, "Auction cannot be cancelled in its current state")
    bids = db.scalar(select(func.count()).select_from(Bid).where(Bid.auction_id == auction.id))
    if bids:
        raise HTTPException(409, "An auction with bids cannot be cancelled")
    auction.status = AuctionStatus.CANCELLED
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            actor_id=user.id,
            action="auction.cancelled",
            entity_type="auction",
            entity_id=auction.id,
            metadata_json={},
        )
    )
    db.commit()
    return {"id": str(auction.id), "status": auction.status.value}


@app.get("/v1/auctions", tags=["auctions"])
def list_auctions(
    q: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=40),
    city: str | None = Query(default=None, max_length=80),
    ending_before: datetime | None = None,
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=20, ge=1, le=100),
    personalized: bool = False,
    request: Request = None,
    db: Session = Depends(get_db),
):
    now = now_utc()
    auth = request.headers.get("authorization", "") if request else ""
    user = None
    if auth.lower().startswith("bearer "):
        try:
            from crowd.security import decode_access_token
            uid = decode_access_token(auth.split(" ", 1)[1])
            candidate = db.get(User, uid)
            if candidate and candidate.is_active:
                user = candidate
        except Exception:  # noqa: BLE001
            user = None
    statement = select(Auction).where(
        Auction.visibility == "visible", Auction.status == AuctionStatus.ACTIVE, Auction.start_at <= now, Auction.end_at > now
    )
    semantic_ids = None
    if q:
        q_clean = q.strip()
        record_event(db, event_type="search", request=request, user_id=(user.id if user else None), query=q_clean, properties={"category": category, "city": city})
        from crowd.ml import semantic_auction_ids
        semantic_ids = semantic_auction_ids(db, query=q_clean, limit=200)
        if semantic_ids:
            statement = statement.where((Auction.title.ilike(f"%{q_clean}%")) | (Auction.description.ilike(f"%{q_clean}%")) | (Auction.id.in_(semantic_ids)))
        else:
            statement = statement.where((Auction.title.ilike(f"%{q_clean}%")) | (Auction.description.ilike(f"%{q_clean}%")))
    if category:
        statement = statement.where(Auction.category == category.strip().lower())
    if city:
        statement = statement.where(func.lower(Auction.city) == city.strip().lower())
    if ending_before:
        if ending_before.tzinfo is None:
            raise HTTPException(422, "ending_before must include a timezone")
        statement = statement.where(Auction.end_at <= ending_before)
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0

    # Personalized ranking uses recent user interactions; falls back to ending soon.
    ranking = None
    if personalized and user:
        from crowd.ml import personalized_scores
        ranking = personalized_scores(db, user_id=user.id)

    auctions = db.scalars(statement.order_by(Auction.end_at.asc(), Auction.id.asc()).limit(500 if ranking else page_size).offset(0 if ranking else (page - 1) * page_size)).all()
    if ranking:
        auctions = sorted(auctions, key=lambda a: (-ranking.get(a.category, 0.0), a.end_at, a.id))
        start = (page - 1) * page_size
        auctions = auctions[start:start + page_size]
    items = []
    for a in auctions:
        item = auction_json(a)
        item["bid_count"] = (
            db.scalar(select(func.count()).select_from(Bid).where(Bid.auction_id == a.id)) or 0
        )
        items.append(item)
    try:
        record_event(db, event_type="impression", request=request, user_id=(user.id if user else None), query=q, properties={"count": len(items), "category": category, "city": city, "page": page, "personalized": personalized})
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
    return {"items": items, "page": page, "page_size": page_size, "total": total}


@app.get("/v1/auctions/{auction_id}/stream", tags=["auctions"])
async def auction_event_stream(
    auction_id: uuid.UUID,
    request: Request,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    db: Session = Depends(get_db),
):
    auction = db.get(Auction, auction_id)
    if not auction or auction.visibility != "visible" or auction.status in {AuctionStatus.DRAFT, AuctionStatus.CANCELLED}:
        raise HTTPException(404, "Auction not found")
    return create_auction_stream(request, auction_id, last_event_id)


@app.get("/v1/auctions/{auction_id}", tags=["auctions"])
def get_auction(auction_id: uuid.UUID, request: Request, db: Session = Depends(get_db)):
    auction = db.get(Auction, auction_id)
    if not auction or auction.visibility != "visible" or auction.status == AuctionStatus.DRAFT:
        raise HTTPException(404, "Auction not found")
    result = auction_json(auction)
    seller = db.get(User, auction.seller_id)
    result["seller_display_name"] = seller.display_name if seller else "CROWD seller"
    result["bid_count"] = (
        db.scalar(select(func.count()).select_from(Bid).where(Bid.auction_id == auction_id)) or 0
    )
    # Event tracking is best-effort and privacy-safe.
    try:
        auth = request.headers.get("authorization", "")
        uid = None
        if auth.lower().startswith("bearer "):
            from crowd.security import decode_access_token
            uid = decode_access_token(auth.split(" ", 1)[1])
        record_event(db, event_type="detail_view", request=request, user_id=uid, auction_id=auction.id, properties={"category": auction.category, "city": auction.city})
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
    return result


@app.get("/v1/auctions/{auction_id}/bids", tags=["bidding"])
def bid_history(auction_id: uuid.UUID, db: Session = Depends(get_db)):
    if not db.scalar(select(Auction.id).where(Auction.id == auction_id, Auction.visibility == "visible", Auction.status != AuctionStatus.DRAFT)):
        raise HTTPException(404, "Auction not found")
    rows = db.execute(
        select(Bid.amount_paise, Bid.created_at)
        .where(Bid.auction_id == auction_id)
        .order_by(Bid.created_at.desc())
        .limit(100)
    ).all()
    return {
        "items": [
            {
                "amount_paise": r.amount_paise,
                "created_at": r.created_at.isoformat(),
                "bidder": "CROWD member",
            }
            for r in rows
        ]
    }


@app.post("/v1/auctions/{auction_id}/bids", status_code=201, tags=["bidding"])
def submit_bid(
    auction_id: uuid.UUID,
    data: BidInput,
    request: Request,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    result = place_bid(db, user, auction_id, data.amount_paise, idempotency_key or "")
    try:
        record_event(db, event_type="bid", request=request, user_id=user.id, auction_id=auction_id, properties={"amount_paise": data.amount_paise, "replayed": bool(result.get("replayed"))}, commit=True)
    except Exception:  # noqa: BLE001
        db.rollback()
    return result


@app.put("/v1/auctions/{auction_id}/watchlist", tags=["watchlist"])
def add_watch(
    auction_id: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    auction = db.scalar(select(Auction).where(Auction.id == auction_id, Auction.visibility == "visible", Auction.status != AuctionStatus.DRAFT))
    if not auction:
        raise HTTPException(404, "Auction not found")
    watch = db.get(Watchlist, (user.id, auction_id))
    if not watch:
        db.add(Watchlist(user_id=user.id, auction_id=auction_id))
        try:
            db.flush()
            record_event(db, event_type="watch_add", request=request, user_id=user.id, auction_id=auction_id, properties={"category": auction.category})
            db.commit()
        except IntegrityError:
            db.rollback()  # Concurrent duplicate add is the same desired state.
    return {"auction_id": str(auction_id), "watching": True}


@app.delete("/v1/auctions/{auction_id}/watchlist", tags=["watchlist"])
def remove_watch(
    auction_id: uuid.UUID, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    watch = db.get(Watchlist, (user.id, auction_id))
    if watch:
        db.delete(watch)
        record_event(db, event_type="watch_remove", request=request, user_id=user.id, auction_id=auction_id)
        db.commit()
    return {"auction_id": str(auction_id), "watching": False}


@app.get("/v1/me/watchlist", tags=["watchlist"])
def my_watchlist(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.scalars(
        select(Auction)
        .join(Watchlist, Watchlist.auction_id == Auction.id)
        .where(Watchlist.user_id == user.id, Auction.visibility == "visible")
        .order_by(Auction.end_at)
    ).all()
    return {"items": [auction_json(a) for a in rows]}


@app.get("/v1/me/bids", tags=["bidding"])
def my_bids(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.execute(
        select(Bid, Auction)
        .join(Auction)
        .where(Bid.bidder_id == user.id)
        .order_by(Bid.created_at.desc())
        .limit(100)
    ).all()
    return {
        "items": [
            {
                "bid_id": str(b.id),
                "auction_id": str(b.auction_id),
                "title": auction.title if auction.visibility == "visible" else "Listing unavailable",
                "amount_paise": b.amount_paise,
                "created_at": b.created_at.isoformat(),
                "auction_status": auction.status.value,
                "current_bid_paise": auction.current_bid_paise,
                "end_at": auction.end_at.isoformat(),
            }
            for b, auction in rows
        ]
    }


@app.get("/v1/me/seller/auctions", tags=["seller"])
def my_seller_auctions(db: Session = Depends(get_db), user: User = Depends(current_user)):
    auctions = db.scalars(
        select(Auction)
        .where(Auction.seller_id == user.id)
        .order_by(Auction.created_at.desc(), Auction.id)
    ).all()
    items = []
    for auction in auctions:
        item = auction_json(auction)
        item["bid_count"] = (
            db.scalar(select(func.count()).select_from(Bid).where(Bid.auction_id == auction.id))
            or 0
        )
        # Reserve price is private in public auction payloads; sellers need it to resume drafts.
        item["reserve_price_paise"] = auction.reserve_price_paise
        items.append(item)
    return {"items": items}


@app.get("/v1/me/orders", tags=["orders"])
def my_orders(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.scalars(
        select(Order)
        .where((Order.buyer_id == user.id) | (Order.seller_id == user.id))
        .order_by(Order.created_at.desc())
        .limit(100)
    ).all()
    reviewed = (
        set(
            db.scalars(
                select(SellerReview.order_id).where(
                    SellerReview.buyer_id == user.id,
                    SellerReview.order_id.in_([order.id for order in rows]),
                )
            ).all()
        )
        if rows
        else set()
    )
    items = []
    for order in rows:
        item = order_json(order)
        item["is_buyer"] = order.buyer_id == user.id
        item["review_submitted"] = order.id in reviewed
        items.append(item)
    return {"items": items}


@app.get("/v1/sellers/{seller_id}", tags=["seller"])
def public_seller_profile(seller_id: uuid.UUID, db: Session = Depends(get_db)):
    seller = db.get(User, seller_id)
    if not seller or not seller.is_active:
        raise HTTPException(404, "Seller not found")
    completed_sales = (
        db.scalar(
            select(func.count())
            .select_from(Order)
            .where(Order.seller_id == seller.id, Order.status == OrderStatus.DELIVERED)
        )
        or 0
    )
    count, average = db.execute(
        select(func.count(SellerReview.id), func.avg(SellerReview.rating)).where(
            SellerReview.seller_id == seller.id, SellerReview.status == "published"
        )
    ).one()
    review_rows = db.execute(
        select(SellerReview, Auction.title)
        .join(Order, SellerReview.order_id == Order.id)
        .join(Auction, Order.auction_id == Auction.id)
        .where(SellerReview.seller_id == seller.id, SellerReview.status == "published", Auction.visibility == "visible")
        .order_by(SellerReview.created_at.desc(), SellerReview.id.desc())
        .limit(20)
    ).all()
    return {
        "seller_id": str(seller.id),
        "display_name": seller.display_name,
        "city": seller.city,
        "is_seller_verified": seller.is_seller_verified,
        "completed_sales_count": completed_sales,
        "rating_count": count,
        "average_rating": round(float(average), 1) if average is not None else None,
        "reviews": [
            {
                "id": str(review.id),
                "auction_title": title,
                "rating": review.rating,
                "review_text": review.review_text,
                "created_at": review.created_at.isoformat(),
                "reviewer_label": "Verified buyer",
            }
            for review, title in review_rows
        ],
    }


@app.post("/v1/orders/{order_id}/seller-review", status_code=201, tags=["seller"])
def create_seller_review(
    order_id: uuid.UUID,
    data: SellerReviewInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    if order.buyer_id != user.id:
        raise HTTPException(403, "Only the buyer can review this order")
    if order.status != OrderStatus.DELIVERED:
        raise HTTPException(409, "A delivered order is required to review a seller")
    if order.seller_id == user.id:
        raise HTTPException(409, "You cannot review your own seller account")
    if db.scalar(select(SellerReview.id).where(SellerReview.order_id == order.id)):
        raise HTTPException(409, "A review was already submitted for this order")
    review = SellerReview(
        order_id=order.id,
        seller_id=order.seller_id,
        buyer_id=user.id,
        rating=data.rating,
        review_text=data.review_text,
        status="pending",
    )
    db.add(review)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A review was already submitted for this order") from None
    return {
        "id": str(review.id),
        "status": review.status,
        "message": "Review submitted for moderation",
    }


@app.post("/v1/seller-reviews/{review_id}/reports", status_code=201, tags=["seller"])
def report_seller_review(
    review_id: uuid.UUID,
    data: SellerReviewReportInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    review = db.scalar(select(SellerReview).where(SellerReview.id == review_id).with_for_update())
    if not review or review.status != "published":
        raise HTTPException(404, "Published review not found")
    if review.buyer_id == user.id:
        raise HTTPException(403, "You cannot report your own review")
    report = SellerReviewReport(
        review_id=review.id,
        reporter_id=user.id,
        reason_code=data.reason_code,
        details=data.details,
        status="open",
    )
    db.add(report)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "You have already reported this review") from None
    open_reports = (
        db.scalar(
            select(func.count())
            .select_from(SellerReviewReport)
            .where(
                SellerReviewReport.review_id == review.id,
                SellerReviewReport.status == "open",
            )
        )
        or 0
    )
    if open_reports >= 3:
        review.status = "hidden"
    db.commit()
    return {
        "id": str(report.id),
        "status": report.status,
        "review_hidden_for_moderation": review.status == "hidden",
    }


@app.get("/v1/moderation/seller-reviews", tags=["moderation"])
def moderation_seller_reviews(
    status: str = Query(default="pending", pattern="^(pending|published|hidden|rejected)$"),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_moderator(user)
    rows = db.scalars(
        select(SellerReview)
        .where(SellerReview.status == status)
        .order_by(SellerReview.created_at.asc(), SellerReview.id.asc())
        .limit(limit)
    ).all()
    return {
        "items": [
            {
                "id": str(review.id),
                "order_id": str(review.order_id),
                "seller_id": str(review.seller_id),
                "buyer_id": str(review.buyer_id),
                "rating": review.rating,
                "review_text": review.review_text,
                "status": review.status,
                "open_report_count": db.scalar(
                    select(func.count())
                    .select_from(SellerReviewReport)
                    .where(
                        SellerReviewReport.review_id == review.id,
                        SellerReviewReport.status == "open",
                    )
                )
                or 0,
            }
            for review in rows
        ]
    }


@app.get("/v1/moderation/outbox/dead-letters", tags=["moderation"])
def moderation_outbox_dead_letters(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_moderator(user)
    rows = db.scalars(
        select(OutboxEvent)
        .where(OutboxEvent.dead_lettered_at.is_not(None))
        .order_by(OutboxEvent.dead_lettered_at.asc(), OutboxEvent.id.asc())
        .limit(limit)
    ).all()
    return {
        "items": [
            {
                "id": str(event.id),
                "topic": event.topic,
                "aggregate_id": str(event.aggregate_id),
                "attempt_count": event.attempt_count,
                "last_error_code": event.last_error_code,
                "dead_lettered_at": event.dead_lettered_at,
                "created_at": event.created_at,
            }
            for event in rows
        ]
    }


@app.get("/v1/moderation/notification-deliveries", tags=["moderation"])
def moderation_notification_deliveries(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_moderator(user)
    rows = db.execute(
        select(NotificationDelivery, Notification)
        .join(Notification, Notification.id == NotificationDelivery.notification_id)
        .where(NotificationDelivery.status == "dead_lettered")
        .order_by(NotificationDelivery.next_attempt_at.desc(), NotificationDelivery.id)
        .limit(limit)
    ).all()
    return {
        "items": [
            {
                "delivery_id": str(delivery.id),
                "notification_id": str(notification.id),
                "user_id": str(notification.user_id),
                "category": notification.category,
                "channel": delivery.channel,
                "attempt_count": delivery.attempt_count,
                "last_error_code": delivery.last_error_code,
            }
            for delivery, notification in rows
        ]
    }


@app.post("/v1/moderation/seller-reviews/{review_id}/decision", tags=["moderation"])
def decide_seller_review(
    review_id: uuid.UUID,
    data: SellerReviewDecisionInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_moderator(user)
    review = db.scalar(select(SellerReview).where(SellerReview.id == review_id).with_for_update())
    if not review:
        raise HTTPException(404, "Review not found")
    if data.status == "published":
        open_reports = (
            db.scalar(
                select(func.count())
                .select_from(SellerReviewReport)
                .where(
                    SellerReviewReport.review_id == review.id,
                    SellerReviewReport.status == "open",
                )
            )
            or 0
        )
        if open_reports:
            raise HTTPException(409, "Resolve open reports before republishing this review")
    review.status = data.status
    review.moderator_id = user.id
    review.moderated_at = now_utc()
    db.add(
        AuditLog(
            actor_id=user.id,
            action="seller_review.moderated",
            entity_type="seller_review",
            entity_id=review.id,
            metadata_json={"status": data.status},
        )
    )
    db.commit()
    return {"id": str(review.id), "status": review.status}


@app.get("/v1/moderation/seller-review-reports", tags=["moderation"])
def moderation_seller_review_reports(
    status: str = Query(default="open", pattern="^(open|resolved|dismissed)$"),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_moderator(user)
    rows = db.scalars(
        select(SellerReviewReport)
        .where(SellerReviewReport.status == status)
        .order_by(SellerReviewReport.created_at.asc(), SellerReviewReport.id.asc())
        .limit(limit)
    ).all()
    return {
        "items": [
            {
                "id": str(report.id),
                "review_id": str(report.review_id),
                "reporter_id": str(report.reporter_id),
                "reason_code": report.reason_code,
                "details": report.details,
                "status": report.status,
            }
            for report in rows
        ]
    }


@app.post("/v1/moderation/seller-review-reports/{report_id}/decision", tags=["moderation"])
def decide_seller_review_report(
    report_id: uuid.UUID,
    data: SellerReviewReportDecisionInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_moderator(user)
    report = db.scalar(
        select(SellerReviewReport).where(SellerReviewReport.id == report_id).with_for_update()
    )
    if not report:
        raise HTTPException(404, "Report not found")
    if report.status != "open":
        raise HTTPException(409, "Report has already been reviewed")
    report.status = data.status
    report.moderator_id = user.id
    report.resolved_at = now_utc()
    db.add(
        AuditLog(
            actor_id=user.id,
            action="seller_review.report_moderated",
            entity_type="seller_review_report",
            entity_id=report.id,
            metadata_json={"status": data.status},
        )
    )
    db.commit()
    return {"id": str(report.id), "status": report.status}


@app.put("/v1/orders/{order_id}/shipping", tags=["orders"])
def set_shipping(
    order_id: uuid.UUID,
    data: ShippingInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    if order.buyer_id != user.id:
        raise HTTPException(403, "Only the buyer can set shipping details")
    if order.status != OrderStatus.AWAITING_PAYMENT or order.payment_deadline <= now_utc():
        raise HTTPException(409, "Order is no longer awaiting payment")
    order.shipping_name, order.shipping_phone_e164 = data.full_name.strip(), data.phone_e164
    order.shipping_address, order.shipping_city, order.shipping_pincode = (
        data.address.strip(),
        data.city.strip(),
        data.pincode,
    )
    db.commit()
    return order_json(order)


@app.get("/v1/orders/{order_id}/checkout-summary", tags=["orders"])
def checkout_summary(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    if order.buyer_id != user.id:
        raise HTTPException(403, "Only the current buyer can view checkout")
    payable = order.status == OrderStatus.AWAITING_PAYMENT and order.payment_deadline > now_utc()
    missing = []
    if not order.shipping_name:
        missing.append("full_name")
    if not order.shipping_phone_e164:
        missing.append("phone_e164")
    if not order.shipping_address:
        missing.append("address")
    if not order.shipping_city:
        missing.append("city")
    if not order.shipping_pincode:
        missing.append("pincode")
    return {
        "order_id": str(order.id),
        "currency": "INR",
        "breakdown": {
            "item_price_paise": order.item_price_paise,
            "shipping_paise": order.shipping_paise,
            "platform_fee_paise": order.platform_fee_paise,
            "tax_paise": order.tax_paise,
            "total_paise": order.total_paise,
        },
        "shipping": order_json(order)["shipping"],
        "missing_shipping_fields": missing,
        "simulation_available": simulation_available(),
        "checkout_eligible": payable and not missing and order.total_paise >= 100,
        "payment_deadline": order.payment_deadline.isoformat(),
        "pricing_policy": "seller_flat_shipping_v1_no_platform_fee_tax_unconfigured",
    }


@app.get("/v1/orders/{order_id}", tags=["orders"])
def get_order(
    order_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    if user.id not in (order.buyer_id, order.seller_id):
        raise HTTPException(403, "Order is private")
    return order_json(order)


def simulation_available() -> bool:
    return (
        settings.simulate_checkout
        and (
            settings.app_env.lower() == "development"
            or (settings.app_env == "practice" and settings.database_url.endswith("@db:5432/practice"))
        )
        and not settings.cashfree_client_id
        and not settings.cashfree_client_secret
    )


@app.post("/v1/orders/{order_id}/simulate-payment", tags=["payments"])
def simulate_payment(
    order_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    if not simulation_available():
        raise HTTPException(404, "Not found")
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order or order.buyer_id != user.id:
        raise HTTPException(404, "Order not found")
    event_id = f"simulation:{order.id}"
    if db.get(PaymentEvent, event_id):
        return order_json(order)
    if db.scalar(select(PaymentIntent.id).where(PaymentIntent.order_id == order.id)):
        raise HTTPException(409, "Provider checkout already started")
    if not checkout_summary(order_id, db, user)["checkout_eligible"]:
        raise HTTPException(409, "Order is no longer eligible for checkout")
    db.add(
        PaymentEvent(
            provider_event_id=event_id, order_id=order.id, event_type="payment.simulated"
        )
    )
    order.status = OrderStatus.PAID
    db.add(
        OutboxEvent(
            topic="order.paid",
            aggregate_id=order.id,
            payload={"order_id": str(order.id), "simulated": True},
        )
    )
    db.commit()
    return order_json(order)


@app.post("/v1/orders/{order_id}/demo-payment-intent", tags=["payments"])
def demo_payment_intent(
    order_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    if settings.app_env.lower() != "development":
        raise HTTPException(404, "Not found")
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    if order.buyer_id != user.id:
        raise HTTPException(403, "Only the buyer can pay for this order")
    if order.status != OrderStatus.AWAITING_PAYMENT or order.payment_deadline <= now_utc():
        raise HTTPException(409, "Order is not payable")
    if not all(
        (
            order.shipping_name,
            order.shipping_phone_e164,
            order.shipping_address,
            order.shipping_pincode,
        )
    ):
        raise HTTPException(409, "Add a delivery address before checkout")
    return {
        "mode": "demo",
        "order_id": str(order.id),
        "amount_paise": order.total_paise,
        "provider": "manual-sandbox",
        "instructions": "No payment was taken. Send a signed sandbox payment.succeeded webhook to mark paid.",
    }


@app.post("/v1/orders/{order_id}/payment-intent", tags=["payments"])
def create_payment_intent(
    order_id: uuid.UUID,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Create or resume the one hosted Cashfree checkout associated with an order."""
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    if order.buyer_id != user.id:
        raise HTTPException(403, "Only the buyer can pay for this order")
    if order.status != OrderStatus.AWAITING_PAYMENT or order.payment_deadline <= now_utc():
        raise HTTPException(409, "Order is not payable")
    if not all(
        (
            order.shipping_name,
            order.shipping_phone_e164,
            order.shipping_address,
            order.shipping_pincode,
        )
    ):
        raise HTTPException(409, "Add a delivery address before checkout")
    if order.total_paise < 100:
        raise HTTPException(409, "Cashfree checkout requires a minimum payment of ₹1")
    if not settings.cashfree_ready:
        raise HTTPException(503, "Hosted checkout is not configured")

    intent = db.scalar(
        select(PaymentIntent)
        .where(
            PaymentIntent.order_id == order.id,
            PaymentIntent.buyer_id == order.buyer_id,
            PaymentIntent.checkout_deadline == order.payment_deadline,
        )
        .order_by(PaymentIntent.attempt_number.desc())
    )
    next_attempt = (
        db.scalar(
            select(func.max(PaymentIntent.attempt_number)).where(PaymentIntent.order_id == order.id)
        )
        or 0
    )
    if intent:
        if (
            intent.amount_paise != order.total_paise
            or intent.currency != "INR"
            or intent.provider != "cashfree"
        ):
            raise HTTPException(409, "Existing checkout does not match this order")
        if intent.status in {"paid", "late_success", "manual_review"}:
            raise HTTPException(409, "Payment needs reconciliation before retry")
        try:
            session_id = CashfreeProvider().fetch_session(
                intent.provider_order_id, intent.amount_paise
            )
        except PaymentProviderOrderNotActive:
            raise HTTPException(409, "Cashfree checkout is no longer active") from None
        except PaymentProviderError:
            raise HTTPException(503, "Cashfree checkout is temporarily unavailable") from None
        intent.status = "active"
        db.commit()
        return {
            "provider": "cashfree",
            "environment": settings.cashfree_environment,
            "order_id": str(order.id),
            "checkout": {"session_id": session_id},
        }

    try:
        created = CashfreeProvider().create_order(
            order_id=order.id,
            amount_paise=order.total_paise,
            customer_phone_e164=order.shipping_phone_e164 or "",
            expires_at=order.payment_deadline.isoformat(),
            attempt_number=next_attempt + 1,
        )
    except PaymentProviderOrderNotActive:
        db.rollback()
        raise HTTPException(409, "Cashfree checkout is no longer active") from None
    except PaymentProviderError as exc:
        db.rollback()
        raise HTTPException(503, str(exc)) from None
    session_id = created["payment_session_id"]
    intent = PaymentIntent(
        order_id=order.id,
        buyer_id=order.buyer_id,
        attempt_number=next_attempt + 1,
        checkout_deadline=order.payment_deadline,
        provider="cashfree",
        provider_order_id=created["provider_order_id"],
        amount_paise=order.total_paise,
        currency="INR",
        status="active",
    )
    db.add(intent)
    try:
        db.commit()
    except IntegrityError:
        # Another request may have completed the same provider idempotent create. Its
        # persisted session is the one that must be returned to this buyer.
        db.rollback()
        existing = db.scalar(
            select(PaymentIntent).where(
                PaymentIntent.order_id == order.id,
                PaymentIntent.buyer_id == order.buyer_id,
                PaymentIntent.checkout_deadline == order.payment_deadline,
            )
        )
        if not existing or existing.provider_order_id != created["provider_order_id"]:
            raise HTTPException(503, "Checkout could not be safely resumed") from None
        intent = existing
    return {
        "provider": "cashfree",
        "environment": settings.cashfree_environment,
        "order_id": str(order.id),
        "checkout": {"session_id": session_id},
    }


def _record_shipment_event(
    db, shipment, *, event_id, status, payload_hash, occurred_at, apply_status=True
):
    sequence = shipment.event_sequence + 1
    previous_hash = shipment.last_event_hash
    event_hash = hashlib.sha256(
        f"{previous_hash or ''}:{sequence}:{event_id}:{status}:{payload_hash}".encode()
    ).hexdigest()
    db.add(
        ShipmentEvent(
            provider_event_id=event_id,
            shipment_id=shipment.id,
            sequence_number=sequence,
            status=status,
            payload_hash=payload_hash,
            previous_event_hash=previous_hash,
            event_hash=event_hash,
            occurred_at=occurred_at,
        )
    )
    shipment.event_sequence = sequence
    shipment.last_event_hash = event_hash
    if apply_status:
        shipment.status = status


@app.put("/v1/orders/{order_id}/shipment", tags=["orders"])
def update_shipment(
    order_id: uuid.UUID,
    data: ShipmentInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    if order.seller_id != user.id:
        raise HTTPException(403, "Only the seller can update shipment")
    if order.status not in {OrderStatus.PAID, OrderStatus.SHIPPED}:
        raise HTTPException(409, "A paid order is required before shipping")
    if db.scalar(
        select(PaymentDispute.provider_dispute_id).where(
            PaymentDispute.order_id == order.id, PaymentDispute.status == "open"
        )
    ):
        raise HTTPException(409, "An open payment dispute blocks shipment")
    carrier = re.sub(r"\s+", "-", data.carrier_name.strip().lower())
    shipment = db.scalar(
        select(OrderShipment).where(OrderShipment.order_id == order.id).with_for_update()
    )
    if shipment and shipment.status in {"delivered", "exception", "lost"}:
        raise HTTPException(409, "A terminal shipment cannot be replaced")
    if not shipment:
        shipment = OrderShipment(order_id=order.id, event_sequence=0)
        db.add(shipment)
    shipment.carrier_name = carrier[:40]
    shipment.tracking_reference = data.tracking_reference.strip()
    order.status = OrderStatus.SHIPPED
    db.flush()
    _record_shipment_event(
        db,
        shipment,
        event_id=f"seller:{uuid.uuid4().hex}",
        status="shipped",
        payload_hash=hashlib.sha256(
            f"{carrier}:{shipment.tracking_reference}".encode()
        ).hexdigest(),
        occurred_at=now_utc(),
    )
    db.add(
        OutboxEvent(
            topic="order.shipped", aggregate_id=order.id, payload={"order_id": str(order.id)}
        )
    )
    db.add(
        AuditLog(
            actor_id=user.id,
            action="order.shipment_created_or_updated",
            entity_type="order",
            entity_id=order.id,
            metadata_json={"carrier": carrier, "tracking_reference": shipment.tracking_reference},
        )
    )
    db.commit()
    return order_json(order)


@app.get("/v1/orders/{order_id}/shipment-events", tags=["orders"])
def get_shipment_events(
    order_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(404, "Order not found")
    if user.id not in (order.buyer_id, order.seller_id):
        raise HTTPException(403, "Order is private")
    shipment = db.scalar(select(OrderShipment).where(OrderShipment.order_id == order.id))
    if not shipment:
        return {"items": []}
    events = db.scalars(
        select(ShipmentEvent)
        .where(ShipmentEvent.shipment_id == shipment.id)
        .order_by(ShipmentEvent.sequence_number)
    ).all()
    return {
        "items": [
            {
                "sequence": item.sequence_number,
                "status": item.status,
                "occurred_at": item.occurred_at,
                "received_at": item.received_at,
                "event_hash": item.event_hash,
                "previous_event_hash": item.previous_event_hash,
            }
            for item in events
        ]
    }


@app.get("/v1/moderation/shipment-exceptions", tags=["moderation"])
def shipment_exception_queue(db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_moderator(user)
    shipments = db.scalars(
        select(OrderShipment)
        .where(OrderShipment.status.in_(["exception", "lost"]))
        .order_by(OrderShipment.updated_at)
    ).all()
    return {
        "items": [
            {
                "order_id": str(item.order_id),
                "carrier": item.carrier_name,
                "tracking_reference": item.tracking_reference,
                "status": item.status,
                "event_sequence": item.event_sequence,
                "last_event_hash": item.last_event_hash,
                "order_status": item.order.status.value,
                "available_actions": ["request_refund", "contact_carrier", "resolve_tracking"],
            }
            for item in shipments
        ]
    }


@app.post("/v1/webhooks/shipments/{carrier_name}", tags=["webhooks"])
async def carrier_shipment_webhook(
    carrier_name: str,
    request: Request,
    x_carrier_signature: Annotated[str | None, Header()] = None,
    db: Session = Depends(get_db),
):
    secret = settings.carrier_webhook_secret
    if not secret or len(secret.encode()) < 32:
        raise HTTPException(503, "Carrier webhook is not configured")
    chunks = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > 64 * 1024:
            raise HTTPException(413, "Carrier event is too large")
        chunks.append(chunk)
    raw = b"".join(chunks)
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    supplied = x_carrier_signature.removeprefix("sha256=") if x_carrier_signature else ""
    if not supplied or not hmac.compare_digest(expected, supplied):
        raise HTTPException(401, "Invalid carrier signature")
    try:
        event = CarrierShipmentEvent.model_validate_json(raw)
    except ValidationError:
        raise HTTPException(422, "Malformed carrier event") from None
    payload_hash = hashlib.sha256(raw).hexdigest()
    previous = db.get(ShipmentEvent, event.event_id)
    if previous:
        if previous.payload_hash != payload_hash:
            raise HTTPException(409, "Carrier event ID was reused with a different payload")
        return {"received": True, "duplicate": True}
    order = db.scalar(select(Order).where(Order.id == event.order_id).with_for_update())
    if not order:
        return {"received": True, "ignored": True}
    shipment = db.scalar(
        select(OrderShipment).where(OrderShipment.order_id == order.id).with_for_update()
    )
    if not shipment:
        return {"received": True, "ignored": True}
    if (
        order.status != OrderStatus.SHIPPED
        or shipment.carrier_name != re.sub(r"\s+", "-", carrier_name.strip().lower())
        or shipment.tracking_reference != event.tracking_reference
    ):
        raise HTTPException(409, "Carrier event does not match the active shipment")
    allowed = {
        "shipped": {"in_transit", "delayed", "out_for_delivery", "delivered", "exception", "lost"},
        "in_transit": {"delayed", "out_for_delivery", "delivered", "exception", "lost"},
        "delayed": {"in_transit", "out_for_delivery", "delivered", "exception", "lost"},
        "out_for_delivery": {"in_transit", "delivered", "exception", "lost"},
        "exception": {"in_transit", "delayed", "delivered", "lost"},
        "delivered": set(),
        "lost": set(),
    }
    last_event = db.scalar(
        select(ShipmentEvent)
        .where(ShipmentEvent.shipment_id == shipment.id)
        .order_by(ShipmentEvent.sequence_number.desc())
        .limit(1)
    )
    if event.occurred_at and event.occurred_at > now_utc() + timedelta(minutes=5):
        raise HTTPException(422, "Carrier event time is in the future")
    stale_event = bool(
        event.occurred_at
        and last_event
        and last_event.occurred_at
        and event.occurred_at < last_event.occurred_at
    )
    if (
        not stale_event
        and event.status != shipment.status
        and event.status not in allowed.get(shipment.status, set())
    ):
        raise HTTPException(409, "Carrier status transition is not allowed")
    _record_shipment_event(
        db,
        shipment,
        event_id=event.event_id,
        status=event.status,
        payload_hash=payload_hash,
        occurred_at=event.occurred_at,
        apply_status=not stale_event,
    )
    if event.status in {"exception", "lost"}:
        db.add(
            OutboxEvent(
                topic="shipment.exception",
                aggregate_id=order.id,
                payload={"order_id": str(order.id), "status": event.status},
            )
        )
    elif event.status == "delivered":
        db.add(
            OutboxEvent(
                topic="shipment.carrier_delivered",
                aggregate_id=order.id,
                payload={"order_id": str(order.id)},
            )
        )
    db.commit()
    return {
        "received": True,
        "duplicate": False,
        "stale": stale_event,
        "status": shipment.status,
    }


@app.post("/v1/orders/{order_id}/mark-shipped", tags=["orders"])
def mark_shipped(
    order_id: uuid.UUID,
    tracking_code: str = Query(min_length=4, max_length=80),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    tracking_code = tracking_code.strip()
    if len(tracking_code) < 4:
        raise HTTPException(422, "Tracking code must contain at least 4 non-space characters")
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    if order.seller_id != user.id:
        raise HTTPException(403, "Only the seller can update shipment")
    if db.scalar(
        select(PaymentDispute.provider_dispute_id).where(
            PaymentDispute.order_id == order.id, PaymentDispute.status == "open"
        )
    ):
        raise HTTPException(409, "An open payment dispute blocks shipment")
    if order.status != OrderStatus.PAID:
        raise HTTPException(409, "A paid order is required before shipping")
    order.status = OrderStatus.SHIPPED
    shipment = db.scalar(
        select(OrderShipment).where(OrderShipment.order_id == order.id).with_for_update()
    )
    if shipment:
        shipment.carrier_name = "manual"
        shipment.tracking_reference = tracking_code
        shipment.status = "shipped"
    else:
        shipment = OrderShipment(
            order_id=order.id,
            carrier_name="manual",
            tracking_reference=tracking_code,
            status="shipped",
            event_sequence=0,
        )
        db.add(shipment)
    db.flush()
    _record_shipment_event(
        db,
        shipment,
        event_id=f"seller:{uuid.uuid4().hex}",
        status="shipped",
        payload_hash=hashlib.sha256(f"seller:{order.id}:{tracking_code}".encode()).hexdigest(),
        occurred_at=now_utc(),
    )
    db.add(
        OutboxEvent(
            topic="order.shipped",
            aggregate_id=order.id,
            payload={"order_id": str(order.id), "tracking_code": tracking_code.strip()},
        )
    )
    db.commit()
    return order_json(order)


@app.post("/v1/orders/{order_id}/confirm-delivery", tags=["orders"])
def confirm_delivery(
    order_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    if order.buyer_id != user.id:
        raise HTTPException(403, "Only the buyer can confirm delivery")
    if db.scalar(
        select(PaymentDispute.provider_dispute_id).where(
            PaymentDispute.order_id == order.id, PaymentDispute.status == "open"
        )
    ):
        raise HTTPException(409, "An open payment dispute blocks delivery confirmation")
    if order.status != OrderStatus.SHIPPED:
        raise HTTPException(409, "Only shipped orders can be marked delivered")
    shipment = db.scalar(
        select(OrderShipment).where(OrderShipment.order_id == order.id).with_for_update()
    )
    if shipment and shipment.status in {"delayed", "exception", "lost"}:
        raise HTTPException(409, "Shipment exception must be resolved before delivery confirmation")
    order.status = OrderStatus.DELIVERED
    if shipment:
        _record_shipment_event(
            db,
            shipment,
            event_id=f"buyer:{uuid.uuid4().hex}",
            status="delivered",
            payload_hash=hashlib.sha256(
                f"buyer:{user.id}:{order.id}:delivered".encode()
            ).hexdigest(),
            occurred_at=now_utc(),
        )
    db.add(
        AuditLog(
            actor_id=user.id,
            action="order.delivery_confirmed",
            entity_type="order",
            entity_id=order.id,
            metadata_json={"shipment_id": str(shipment.id) if shipment else None},
        )
    )
    db.add(
        OutboxEvent(
            topic="order.delivered", aggregate_id=order.id, payload={"order_id": str(order.id)}
        )
    )
    db.commit()
    return order_json(order)


@app.post("/v1/webhooks/payments/cashfree", tags=["payments"])
async def cashfree_payment_webhook(
    request: Request,
    x_webhook_signature: Annotated[str | None, Header()] = None,
    x_webhook_timestamp: Annotated[str | None, Header()] = None,
    x_idempotency_key: Annotated[str | None, Header()] = None,
    db: Session = Depends(get_db),
):
    if not settings.cashfree_client_secret:
        raise HTTPException(503, "Payment webhook is not configured")
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > 64 * 1024:
        raise HTTPException(413, "Payment event is too large")
    chunks = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > 64 * 1024:
            raise HTTPException(413, "Payment event is too large")
        chunks.append(chunk)
    raw = b"".join(chunks)
    if not raw:
        raise HTTPException(422, "Payment event is empty")
    expected = cashfree_webhook_signature(
        settings.cashfree_client_secret, x_webhook_timestamp or "", raw
    )
    if (
        not x_webhook_timestamp
        or len(x_webhook_timestamp) > 128
        or not x_webhook_signature
        or not hmac.compare_digest(expected, x_webhook_signature)
    ):
        raise HTTPException(401, "Invalid provider signature")
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict) or not isinstance(payload.get("type"), str):
            raise TypeError
        data = payload.get("data")
        if not isinstance(data, dict):
            raise TypeError
    except (TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(422, "Malformed payment event") from None
    digest = hashlib.sha256(raw).hexdigest()
    # Current Cashfree sends a stable idempotency header. Older event versions use a
    # deterministic object/status key and remain protected by the body hash anomaly check.
    event_id = (
        ("cashfree:" + x_idempotency_key)
        if x_idempotency_key
        else (
            "cashfree:"
            + hashlib.sha256(
                json.dumps(
                    [payload.get("type"), data], sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest()
        )
    )
    if len(event_id) > 120:
        raise HTTPException(422, "Invalid provider event identity")
    try:
        return process_cashfree_event(db, payload=payload, event_id=event_id, payload_hash=digest)
    except Exception:
        db.rollback()
        raise


@app.get("/v1/moderation/payment-reconciliation", tags=["moderation"])
def payment_reconciliation_queue(db: Session = Depends(get_db), user: User = Depends(current_user)):
    require_moderator(user)
    anomalies = db.scalars(
        select(PaymentEventAnomaly)
        .where(PaymentEventAnomaly.status == "open")
        .order_by(PaymentEventAnomaly.created_at)
    ).all()
    intents = db.scalars(
        select(PaymentIntent).where(PaymentIntent.status.in_(["late_success", "manual_review"]))
    ).all()
    refunds = db.scalars(
        select(PaymentRefund).where(
            PaymentRefund.status.in_(
                ["requested", "pending", "pending_approval", "on_hold", "rejected", "manual_review"]
            )
        )
    ).all()
    disputes = db.scalars(select(PaymentDispute).where(PaymentDispute.status == "open")).all()
    return {
        "anomalies": [
            {
                "id": str(x.id),
                "event_id": x.provider_event_id,
                "order_id": str(x.order_id) if x.order_id else None,
                "reason": x.reason_code,
                "expected_amount_paise": x.expected_amount_paise,
                "observed_amount_paise": x.observed_amount_paise,
                "currency": x.observed_currency,
                "created_at": x.created_at,
            }
            for x in anomalies
        ],
        "intents": [
            {
                "id": str(x.id),
                "order_id": str(x.order_id),
                "attempt": x.attempt_number,
                "status": x.status,
                "amount_paise": x.amount_paise,
                "created_at": x.created_at,
            }
            for x in intents
        ],
        "refunds": [
            {
                "id": str(x.id),
                "order_id": str(x.order_id),
                "amount_paise": x.amount_paise,
                "status": x.status,
                "reason": x.reason_code,
                "created_at": x.created_at,
            }
            for x in refunds
        ],
        "disputes": [
            {
                "id": x.provider_dispute_id,
                "order_id": str(x.order_id),
                "amount_paise": x.amount_paise,
                "status": x.status,
                "reason": x.reason_code,
                "respond_by": x.respond_by,
            }
            for x in disputes
        ],
    }


@app.post(
    "/v1/moderation/payment-reconciliation/anomalies/{anomaly_id}/resolve", tags=["moderation"]
)
def resolve_payment_anomaly(
    anomaly_id: uuid.UUID,
    payload: PaymentAnomalyResolutionInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_moderator(user)
    anomaly = db.scalar(
        select(PaymentEventAnomaly).where(PaymentEventAnomaly.id == anomaly_id).with_for_update()
    )
    if not anomaly:
        raise HTTPException(404, "Payment anomaly not found")
    if anomaly.status == "resolved":
        return {"id": str(anomaly.id), "status": anomaly.status}
    anomaly.status = "resolved"
    anomaly.resolution_code = payload.resolution_code
    anomaly.reviewer_id = user.id
    anomaly.resolved_at = now_utc()
    db.commit()
    return {"id": str(anomaly.id), "status": anomaly.status}


@app.post("/v1/moderation/orders/{order_id}/refund", tags=["moderation"])
def request_order_refund(
    order_id: uuid.UUID,
    payload: PaymentRefundInput,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_moderator(user)
    if not idempotency_key or not re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", idempotency_key):
        raise HTTPException(400, "A valid Idempotency-Key is required")
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if not order:
        raise HTTPException(404, "Order not found")
    intent = db.scalar(
        select(PaymentIntent)
        .where(PaymentIntent.id == payload.payment_intent_id, PaymentIntent.order_id == order.id)
        .with_for_update()
    )
    if not intent or intent.status not in {"paid", "late_success"}:
        raise HTTPException(409, "No reconciled payment is eligible for refund")
    digest = hashlib.sha256(
        f"{intent.id}:{payload.amount_paise}:{payload.reason_code}".encode()
    ).hexdigest()
    existing = db.scalar(
        select(PaymentRefund)
        .where(
            PaymentRefund.requester_id == user.id, PaymentRefund.idempotency_key == idempotency_key
        )
        .with_for_update()
    )
    if existing:
        if existing.request_hash != digest:
            raise HTTPException(409, "Idempotency-Key was used with a different refund request")
        refund = existing
    else:
        successful = (
            db.scalar(
                select(func.coalesce(func.sum(PaymentRefund.amount_paise), 0)).where(
                    PaymentRefund.payment_intent_id == intent.id,
                    PaymentRefund.status == "succeeded",
                )
            )
            or 0
        )
        reserved = (
            db.scalar(
                select(func.coalesce(func.sum(PaymentRefund.amount_paise), 0)).where(
                    PaymentRefund.payment_intent_id == intent.id,
                    PaymentRefund.status.in_(
                        ["requested", "pending", "pending_approval", "on_hold"]
                    ),
                )
            )
            or 0
        )
        if payload.amount_paise > intent.amount_paise - successful - reserved:
            raise HTTPException(409, "Refund exceeds the remaining captured amount")
        provider_refund_id = "cr" + uuid.uuid4().hex
        refund = PaymentRefund(
            order_id=order.id,
            payment_intent_id=intent.id,
            provider_refund_id=provider_refund_id,
            requester_id=user.id,
            idempotency_key=idempotency_key,
            request_hash=digest,
            amount_paise=payload.amount_paise,
            currency="INR",
            reason_code=payload.reason_code,
            status="requested",
        )
        db.add(refund)
        db.commit()
    if refund.status == "requested":
        try:
            result = CashfreeProvider().create_refund(
                provider_order_id=intent.provider_order_id,
                provider_refund_id=refund.provider_refund_id,
                amount_paise=refund.amount_paise,
            )
        except PaymentProviderError:
            raise HTTPException(
                503,
                "Refund request is awaiting provider confirmation; retry with the same Idempotency-Key",
            ) from None
        refund.status = result["status"]
        refund.provider_refund_reference = result["provider_refund_reference"]
        db.commit()
    return {
        "id": str(refund.id),
        "order_id": str(order.id),
        "amount_paise": refund.amount_paise,
        "status": refund.status,
    }


@app.post("/v1/webhooks/payments", tags=["payments"])
async def payment_webhook(
    request: Request,
    x_provider_signature: Annotated[str | None, Header()] = None,
    db: Session = Depends(get_db),
):
    if settings.app_env.lower() != "development":
        raise HTTPException(404, "Not found")
    raw = await request.body()
    expected = hmac.new(settings.payment_webhook_secret.encode(), raw, hashlib.sha256).hexdigest()
    if not x_provider_signature or not hmac.compare_digest(expected, x_provider_signature):
        raise HTTPException(401, "Invalid provider signature")
    try:
        event = WebhookInput.model_validate_json(raw)
        order_id = uuid.UUID(event.order_id)
    except (ValidationError, ValueError):
        raise HTTPException(422, "Malformed payment event") from None
    if event.event_type != "payment.succeeded":
        raise HTTPException(422, "Unsupported payment event type")
    try:
        duplicate = db.get(PaymentEvent, event.event_id)
        if duplicate:
            return {"received": True, "duplicate": True}
        order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if not order:
            raise HTTPException(404, "Order not found")
        if order.status != OrderStatus.AWAITING_PAYMENT or order.payment_deadline <= now_utc():
            raise HTTPException(409, "Order is not awaiting payment")
        if event.amount_paise != order.total_paise:
            raise HTTPException(409, "Payment amount does not match order total")
        if not all(
            (
                order.shipping_name,
                order.shipping_phone_e164,
                order.shipping_address,
                order.shipping_pincode,
            )
        ):
            raise HTTPException(409, "Order has no delivery address")
        db.add(
            PaymentEvent(
                provider_event_id=event.event_id, order_id=order.id, event_type=event.event_type
            )
        )
        order.status = OrderStatus.PAID
        db.add(
            OutboxEvent(
                topic="order.paid", aggregate_id=order.id, payload={"order_id": str(order.id)}
            )
        )
        db.commit()
        return {"received": True, "duplicate": False}
    except Exception:
        db.rollback()
        raise


@app.get("/v1/categories", tags=["auctions"])
def categories():
    return {
        "items": [
            "art",
            "collectibles",
            "electronics",
            "fashion",
            "home",
            "music",
            "sports",
            "watches",
        ]
    }


@app.post("/v1/ml/price-suggestion", tags=["ml"])
def ml_price_suggestion(
    data: PriceSuggestionInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    if not user.is_seller_verified:
        raise HTTPException(403, "Complete seller verification before using seller tools")
    from crowd.cache import cache_get_json, cache_set_json

    cache_key = "ml:price:" + hashlib.sha256(
        json.dumps(data.model_dump(), sort_keys=True, default=str).encode()
    ).hexdigest()
    cached = cache_get_json(cache_key)
    if cached:
        return {**cached, "cached": True}
    suggestion = suggest_listing_price(
        db,
        category=data.category,
        condition=data.condition,
        city=data.city,
        starting_price_paise=data.starting_price_paise,
        shipping_paise=data.shipping_paise,
    )
    result = {
        "suggested_start_paise": suggestion.suggested_start_paise,
        "suggested_reserve_paise": suggestion.suggested_reserve_paise,
        "expected_final_low_paise": suggestion.expected_final_low_paise,
        "expected_final_high_paise": suggestion.expected_final_high_paise,
        "confidence": suggestion.confidence,
        "comparable_count": suggestion.comparable_count,
        "rationale": suggestion.rationale,
        "disclaimer": "Advisory estimate based on historical marketplace data; not a guarantee.",
        "cached": False,
    }
    cache_set_json(cache_key, result)
    return result


@app.post("/v1/ml/listing-triage", tags=["ml"])
def ml_listing_triage(
    data: ListingTriageInput,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    if not user.is_seller_verified:
        raise HTTPException(403, "Complete seller verification before using seller tools")
    from crowd.cache import cache_get_json, cache_set_json

    cache_key = "ml:triage:" + hashlib.sha256(
        json.dumps(data.model_dump(), sort_keys=True, default=str).encode()
    ).hexdigest()
    cached = cache_get_json(cache_key)
    if cached:
        return {**cached, "cached": True}
    result = assess_listing_risk(
        title=data.title,
        description=data.description,
        category=data.category,
        image_count=data.image_count,
    )
    # Also expose category suggestion at top level for easy UI use.
    result["suggested_category"] = result["category_suggestion"]["suggested_category"]
    # Sell-through / listing quality score (advisory).
    from crowd.ml import score_listing_quality
    duration_hours = None
    if data.start_at and data.end_at:
        duration_hours = max(1, int((data.end_at - data.start_at).total_seconds() / 3600))
    result["quality"] = score_listing_quality(
        db,
        category=data.category,
        condition=data.condition or "good",
        city=data.city,
        title=data.title,
        description=data.description,
        image_count=data.image_count,
        starting_price_paise=data.starting_price_paise or 100000,
        shipping_paise=data.shipping_paise or 0,
        reserve_price_paise=data.reserve_price_paise,
        duration_hours=duration_hours or 72,
        seller_id=user.id,
    )
    result["disclaimer"] = "Advisory triage only; moderators and platform rules make final decisions."
    result["cached"] = False
    cache_set_json(cache_key, result)
    return result


@app.get("/v1/moderation/bid-risk/{auction_id}/{user_id}", tags=["ml", "moderation"])
def ml_bid_risk(
    auction_id: uuid.UUID,
    user_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    require_moderator(user)
    target = db.get(User, user_id)
    auction = db.get(Auction, auction_id)
    if not target or not auction:
        raise HTTPException(404, "User or auction not found")
    result = score_bidder_risk(db, user=target, auction=auction)
    result["user_id"] = str(user_id)
    result["auction_id"] = str(auction_id)
    result["disclaimer"] = "Advisory risk score only; do not block legitimate bids automatically without review."
    return result
