"""Contact verification challenge storage and delivery adapters."""

import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import datetime, timedelta
from functools import lru_cache

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from crowd.config import settings
from crowd.models import OutboxEvent, User, VerificationChallenge, now_utc

logger = logging.getLogger(__name__)
CHALLENGE_TTL = timedelta(minutes=10)
RESEND_COOLDOWN = timedelta(seconds=60)
CONTACT_REQUEST_WINDOW = timedelta(minutes=15)
CONTACT_REQUEST_LIMIT = 3
IP_REQUEST_WINDOW = timedelta(hours=1)
IP_REQUEST_LIMIT = 20
MAX_ATTEMPTS = 5
RETENTION = timedelta(hours=24)


class ChallengeRateLimited(Exception):
    pass


class VerificationProviderError(Exception):
    pass


def _keyed_hash(value: str) -> str:
    key = settings.verification_code_secret.encode("utf-8")
    if len(key) < 32 or key.startswith(b"local-only-") and settings.app_env != "development":
        raise VerificationProviderError("Verification security key is not configured")
    return hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()


def _code_digest(challenge_id: uuid.UUID, code: str) -> str:
    return _keyed_hash(f"{challenge_id}:{code}")


def _channel_verified(user: User, channel: str) -> bool:
    return bool(user.email_verified_at if channel == "email" else user.phone_verified_at)


def _contact(user: User, channel: str) -> str:
    value = user.email if channel == "email" else user.phone_e164
    if not value:
        raise ValueError("Contact point is missing")
    return value


def _client(client_name: str):
    try:
        import boto3
    except ImportError as exc:
        raise VerificationProviderError("AWS delivery SDK is unavailable") from exc
    return boto3.client(client_name, region_name=settings.aws_region)


@lru_cache(maxsize=2)
def _aws_client(client_name: str):
    return _client(client_name)


def deliver_code(channel: str, destination: str, code: str) -> str | None:
    """Deliver without logging code or destination; return code only for explicit dev mode."""
    if (
        settings.app_env.lower() == "development"
        and settings.verification_provider == "development"
    ):
        return code if settings.allow_dev_verification_codes else None
    if settings.verification_provider != "aws":
        raise VerificationProviderError("Contact verification provider is not configured")

    message = f"CROWD verification code: {code}. It expires in 10 minutes. Do not share it."
    try:
        if channel == "email":
            if not settings.aws_ses_from_address:
                raise VerificationProviderError("Email sender is not configured")
            _aws_client("sesv2").send_email(
                FromEmailAddress=settings.aws_ses_from_address,
                Destination={"ToAddresses": [destination]},
                Content={
                    "Simple": {
                        "Subject": {"Data": "Your CROWD verification code", "Charset": "UTF-8"},
                        "Body": {"Text": {"Data": message, "Charset": "UTF-8"}},
                    }
                },
            )
        elif channel == "phone":
            required = (
                settings.aws_sms_origination_identity,
                settings.aws_india_entity_id,
                settings.aws_india_template_id,
            )
            if any(not value for value in required):
                raise VerificationProviderError("Indian SMS sender registration is not configured")
            _aws_client("pinpoint-sms-voice-v2").send_text_message(
                DestinationPhoneNumber=destination,
                OriginationIdentity=settings.aws_sms_origination_identity,
                MessageBody=message,
                MessageType="TRANSACTIONAL",
                TimeToLive=int(CHALLENGE_TTL.total_seconds()),
                DestinationCountryParameters={
                    "IN_ENTITY_ID": settings.aws_india_entity_id,
                    "IN_TEMPLATE_ID": settings.aws_india_template_id,
                },
            )
        else:
            raise VerificationProviderError("Unsupported verification channel")
    except VerificationProviderError:
        raise
    except (
        Exception
    ) as exc:  # SDK errors can contain provider metadata; never return them to clients.
        logger.warning("Contact verification delivery failed (channel=%s)", channel)
        raise VerificationProviderError("Verification delivery is unavailable") from exc
    return None


def issue_challenge(
    db: Session,
    user: User,
    channel: str,
    requester: str,
    *,
    flow_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> tuple[VerificationChallenge, str]:
    now = now or now_utc()
    if channel not in {"email", "phone"}:
        raise ValueError("Unsupported verification channel")
    if _channel_verified(user, channel):
        raise ValueError("Contact point is already verified")

    contact_hash = _keyed_hash(f"{channel}:{_contact(user, channel).strip().lower()}")
    requester_hash = _keyed_hash(f"requester:{requester or 'unknown'}")
    if db.get_bind().dialect.name == "postgresql":
        lock_key = int(requester_hash[:16], 16)
        if lock_key >= 2**63:
            lock_key -= 2**64
        db.execute(text("SELECT pg_advisory_xact_lock(:lock_key)"), {"lock_key": lock_key})
    user = db.scalar(select(User).where(User.id == user.id).with_for_update())
    if not user or not user.is_active or _channel_verified(user, channel):
        raise ValueError("Contact point is unavailable")
    db.execute(
        delete(VerificationChallenge).where(VerificationChallenge.created_at < now - RETENTION)
    )

    contact_requests = (
        db.scalar(
            select(func.count())
            .select_from(VerificationChallenge)
            .where(
                VerificationChallenge.contact_hash == contact_hash,
                VerificationChallenge.created_at >= now - CONTACT_REQUEST_WINDOW,
            )
        )
        or 0
    )
    ip_requests = (
        db.scalar(
            select(func.count())
            .select_from(VerificationChallenge)
            .where(
                VerificationChallenge.requester_hash == requester_hash,
                VerificationChallenge.created_at >= now - IP_REQUEST_WINDOW,
            )
        )
        or 0
    )
    latest = db.scalar(
        select(VerificationChallenge)
        .where(
            VerificationChallenge.user_id == user.id,
            VerificationChallenge.channel == channel,
        )
        .order_by(VerificationChallenge.created_at.desc())
        .limit(1)
    )
    if latest and latest.created_at > now - RESEND_COOLDOWN:
        raise ChallengeRateLimited
    if contact_requests >= CONTACT_REQUEST_LIMIT or ip_requests >= IP_REQUEST_LIMIT:
        raise ChallengeRateLimited

    challenge_id = uuid.uuid4()
    code = f"{secrets.randbelow(1_000_000):06d}"
    challenge = VerificationChallenge(
        id=challenge_id,
        flow_id=flow_id or uuid.uuid4(),
        user_id=user.id,
        channel=channel,
        contact_hash=contact_hash,
        requester_hash=requester_hash,
        code_digest=_code_digest(challenge_id, code),
        attempts=0,
        created_at=now,
        expires_at=now + CHALLENGE_TTL,
    )
    if latest and latest.consumed_at is None:
        latest.consumed_at = now
    db.add(challenge)
    db.flush()
    return challenge, code


def verify_challenge(db: Session, flow_id: uuid.UUID, channel: str, code: str) -> User | None:
    now = now_utc()
    challenge = db.scalar(
        select(VerificationChallenge)
        .where(
            VerificationChallenge.flow_id == flow_id,
            VerificationChallenge.channel == channel,
            VerificationChallenge.consumed_at.is_(None),
        )
        .order_by(VerificationChallenge.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if not challenge or challenge.expires_at <= now or challenge.attempts >= MAX_ATTEMPTS:
        if challenge and challenge.consumed_at is None:
            challenge.consumed_at = now
            db.commit()
        return None

    challenge.attempts += 1
    if not hmac.compare_digest(challenge.code_digest, _code_digest(challenge.id, code)):
        if challenge.attempts >= MAX_ATTEMPTS:
            challenge.consumed_at = now
        db.commit()
        return None

    challenge.consumed_at = now
    user = db.scalar(select(User).where(User.id == challenge.user_id).with_for_update())
    if not user or not user.is_active:
        db.commit()
        return None
    if channel == "email":
        user.email_verified_at = now
    else:
        user.phone_verified_at = now
    db.add(
        OutboxEvent(
            topic="account.security_notice",
            aggregate_id=user.id,
            payload={"user_id": str(user.id), "kind": "contact_verified"},
        )
    )
    db.commit()
    db.refresh(user)
    return user


def purge_retained_challenges(db: Session, now: datetime | None = None) -> int:
    """Drop expired challenge metadata 24 hours after creation."""
    result = db.execute(
        delete(VerificationChallenge).where(
            VerificationChallenge.created_at < (now or now_utc()) - RETENTION
        )
    )
    db.commit()
    return result.rowcount or 0
