"""Resolve marketplace events into safe, idempotent user notifications."""

import hashlib
import json
import re
import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from crowd.models import (
    Auction,
    Bid,
    Notification,
    NotificationDelivery,
    NotificationPreference,
    Order,
    PushDevice,
    User,
    UserEvent,
    Watchlist,
    now_utc,
)

EVENT_COPY = {
    "outbid": ("bidding", "You were outbid", "A new bid was placed on an auction you bid on."),
    "won": ("bidding", "You won an auction", "An auction you bid on has ended in your favor."),
    "auction_ended": ("bidding", "Your auction has ended", "An auction you listed has ended."),
    "ending_soon": (
        "bidding",
        "An auction is ending soon",
        "An auction you follow is nearing its end.",
    ),
    "offer": ("bidding", "An auction offer is available", "You can now claim an auction offer."),
    "payment_expired": (
        "orders",
        "An order payment window ended",
        "An order's payment window has ended.",
    ),
    "payment_reminder": (
        "orders",
        "Complete your payment",
        "Your order is awaiting payment. Please complete checkout before the deadline.",
    ),
    "paid_buyer": ("orders", "Payment received", "Your order payment was confirmed."),
    "paid_seller": ("orders", "Order payment received", "A buyer's order payment was confirmed."),
    "shipped": ("shipping", "Your order has shipped", "The seller marked your order as shipped."),
    "delivered": ("shipping", "Order delivered", "Your order was marked as delivered."),
    "shipment_issue": ("shipping", "Shipment update", "There is an update about your shipment."),
    "refunded": ("orders", "Order refund update", "The status of an order refund has changed."),
    "security_alert": (
        "security",
        "Security update",
        "A contact method was verified on your CROWD account.",
    ),
}
REQUIRED_COPY = {
    "payment_expired",
    "paid_buyer",
    "paid_seller",
    "refunded",
    "security_alert",
}


def _uuid(value):
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def _recipients(
    db: Session, topic: str, aggregate_id: uuid.UUID, payload: dict
) -> list[tuple[uuid.UUID, str]]:
    """Return user IDs and safe copy keys; ignore malformed or unsupported domain events."""
    if topic == "auction.bid_placed":
        bid_id = _uuid(payload.get("bid_id"))
        bid = db.get(Bid, bid_id) if bid_id else None
        if not bid:
            return []
        previous = db.scalar(
            select(Bid)
            .where(Bid.auction_id == bid.auction_id, Bid.bidder_id != bid.bidder_id)
            .order_by(Bid.amount_paise.desc(), Bid.created_at.asc())
            .limit(1)
        )
        return [(previous.bidder_id, "outbid")] if previous else []
    if topic == "account.security_notice":
        user_id = _uuid(payload.get("user_id"))
        return [(user_id, "security_alert")] if user_id else []
    if topic == "auction.ended":
        auction_id = _uuid(payload.get("auction_id")) or aggregate_id
        auction = db.get(Auction, auction_id)
        if not auction:
            return []
        order = db.scalar(select(Order).where(Order.auction_id == auction.id))
        recipients = [(auction.seller_id, "auction_ended")]
        if order:
            recipients.append((order.buyer_id, "won"))
        return recipients
    if topic == "auction.ending_soon":
        auction_id = _uuid(payload.get("auction_id")) or aggregate_id
        auction = db.get(Auction, auction_id)
        if not auction:
            return []
        users = set(db.scalars(select(Watchlist.user_id).where(Watchlist.auction_id == auction_id)))
        users.update(db.scalars(select(Bid.bidder_id).where(Bid.auction_id == auction_id)))
        users.discard(auction.seller_id)
        now = now_utc()
        recipients = []
        for user_id in users:
            bid_on_auction = db.scalar(select(Bid.id).where(Bid.auction_id == auction_id, Bid.bidder_id == user_id).limit(1)) is not None
            watched = db.get(Watchlist, (user_id, auction_id)) is not None
            recent_auction_event = db.scalar(
                select(UserEvent.id).where(
                    UserEvent.user_id == user_id,
                    UserEvent.auction_id == auction_id,
                    UserEvent.event_type.in_(["detail_view", "click", "watch_add", "bid", "search"]),
                    UserEvent.created_at >= now - timedelta(days=7),
                ).limit(1)
            ) is not None
            recent_platform = db.scalar(
                select(UserEvent.id).where(
                    UserEvent.user_id == user_id,
                    UserEvent.event_type.in_(["bid", "watch_add", "detail_view", "click"]),
                    UserEvent.created_at >= now - timedelta(days=14),
                ).limit(1)
            ) is not None
            # Intent-aware policy: keep users who bid/watched this auction or showed recent intent.
            # Suppress stale/no-intent nudges to reduce notification fatigue.
            if bid_on_auction or (watched and (recent_auction_event or recent_platform)) or recent_auction_event:
                recipients.append((user_id, "ending_soon"))
        return recipients
    if topic == "order.offered_to_next_bidder":
        buyer_id = _uuid(payload.get("buyer_id"))
        return [(buyer_id, "offer")] if buyer_id else []
    if topic.startswith("order."):
        order_id = _uuid(payload.get("order_id")) or aggregate_id
        order = db.get(Order, order_id)
        if not order:
            return []
        if topic == "order.payment_expired":
            return [(order.buyer_id, "payment_expired")]
        if topic == "order.payment_reminder":
            return [(order.buyer_id, "payment_reminder")]
        if topic == "order.paid":
            return [(order.buyer_id, "paid_buyer"), (order.seller_id, "paid_seller")]
        if topic == "order.shipped":
            return [(order.buyer_id, "shipped")]
        if topic == "order.delivered":
            return [(order.seller_id, "delivered")]
        if topic in {"order.refunded", "order.chargeback_lost"}:
            return [(order.buyer_id, "refunded"), (order.seller_id, "refunded")]
    if topic in {"shipment.exception", "shipment.carrier_delivered"}:
        order_id = _uuid(payload.get("order_id"))
        order = db.get(Order, order_id) if order_id else None
        if order:
            return [(order.buyer_id, "shipment_issue")]
    return []


def process_event(db: Session, event: dict) -> int:
    """Insert one inbox row per recipient and channel rows in the SQS transaction."""
    event_id = _uuid(event.get("event_id"))
    aggregate_id = _uuid(event.get("aggregate_id"))
    topic = event.get("topic")
    payload = event.get("payload")
    if (
        not event_id
        or not aggregate_id
        or not isinstance(topic, str)
        or not isinstance(payload, dict)
    ):
        raise ValueError("invalid_event")
    inserted = 0
    for user_id, copy_key in set(_recipients(db, topic, aggregate_id, payload)):
        copy = EVENT_COPY.get(copy_key)
        user = db.get(User, user_id)
        if not copy or not user or not user.is_active:
            continue
        category, title, body = copy
        statement = (
            insert(Notification)
            .values(
                id=uuid.uuid4(),
                event_id=event_id,
                user_id=user_id,
                category=category,
                title=title,
                body=body,
                required=copy_key in REQUIRED_COPY,
            )
            .on_conflict_do_nothing(constraint="uq_notification_event_user")
            .returning(Notification.id)
        )
        notification_id = db.scalar(statement)
        if notification_id is None:
            continue
        inserted += 1
        preference = db.get(NotificationPreference, (user_id, category))
        required = copy_key in REQUIRED_COPY
        email_enabled = required or (preference.email_enabled if preference else False)
        push_enabled = preference.push_enabled if preference else False
        if email_enabled:
            status = "pending" if user.email_verified_at else "suppressed"
            db.add(
                NotificationDelivery(
                    notification_id=notification_id,
                    channel="email",
                    recipient_key="email",
                    status=status,
                    last_error_code=None if status == "pending" else "contact_unverified",
                )
            )
        if push_enabled:
            devices = db.scalars(
                select(PushDevice).where(
                    PushDevice.user_id == user_id, PushDevice.enabled.is_(True)
                )
            ).all()
            for device in devices:
                db.add(
                    NotificationDelivery(
                        notification_id=notification_id,
                        channel="push",
                        recipient_key=str(device.id),
                        status="pending",
                    )
                )
            if not devices:
                db.add(
                    NotificationDelivery(
                        notification_id=notification_id,
                        channel="push",
                        recipient_key="no_device",
                        status="suppressed",
                        last_error_code="no_active_device",
                    )
                )
    return inserted


def register_push_device(db: Session, user: User, platform: str, token: str, sns) -> uuid.UUID:
    """Create an SNS endpoint; persist a token hash only, never the raw device token."""
    from crowd.config import settings

    application_arn = (
        settings.aws_sns_ios_platform_arn
        if platform == "ios"
        else settings.aws_sns_android_platform_arn
    )
    if not application_arn:
        raise RuntimeError("push_provider_not_configured")
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    by_key = db.scalar(
        select(PushDevice).where(PushDevice.device_key == token_hash).with_for_update()
    )
    if by_key and by_key.user_id != user.id:
        raise PermissionError("push_device_already_registered")
    endpoint_arn = sns.create_platform_endpoint(
        PlatformApplicationArn=application_arn,
        Token=token,
        CustomUserData=str(user.id),
    ).get("EndpointArn")
    if not isinstance(endpoint_arn, str) or not endpoint_arn.startswith("arn:"):
        raise RuntimeError("push_endpoint_invalid")
    sns.set_endpoint_attributes(
        EndpointArn=endpoint_arn, Attributes={"Token": token, "Enabled": "true"}
    )
    existing = db.scalar(
        select(PushDevice).where(PushDevice.endpoint_arn == endpoint_arn).with_for_update()
    )
    if existing and existing.user_id != user.id:
        raise PermissionError("push_device_already_registered")
    row = existing or by_key
    if row:
        row.endpoint_arn = endpoint_arn
        row.platform = platform
        row.enabled = True
    else:
        row = PushDevice(
            user_id=user.id,
            device_key=token_hash,
            platform=platform,
            endpoint_arn=endpoint_arn,
            enabled=True,
        )
        db.add(row)
    db.flush()
    return row.id


def safe_provider_error(error: Exception) -> str:
    response = getattr(error, "response", None)
    code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(code or type(error).__name__))[:48]


def _claim_deliveries(batch_size: int) -> list[dict]:
    from crowd.config import settings
    from crowd.database import SessionLocal

    now = now_utc()
    result = []
    with SessionLocal.begin() as db:
        deliveries = db.scalars(
            select(NotificationDelivery)
            .where(
                NotificationDelivery.status == "pending",
                NotificationDelivery.next_attempt_at <= now,
                NotificationDelivery.lease_until.is_(None)
                | (NotificationDelivery.lease_until < now),
            )
            .order_by(NotificationDelivery.next_attempt_at, NotificationDelivery.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        ).all()
        for delivery in deliveries:
            notification = db.get(Notification, delivery.notification_id)
            user = db.get(User, notification.user_id) if notification else None
            if not notification or not user or not user.is_active:
                delivery.status = "suppressed"
                delivery.last_error_code = "recipient_unavailable"
                continue
            preference = db.get(NotificationPreference, (user.id, notification.category))
            channel_enabled = (
                (
                    preference.email_enabled
                    if delivery.channel == "email"
                    else preference.push_enabled
                )
                if preference
                else False
            )
            enabled = notification.required or channel_enabled
            # Re-check preferences at send time so a recently saved opt-out takes effect.
            if not enabled:
                delivery.status = "suppressed"
                delivery.last_error_code = "user_opted_out"
                continue
            endpoint = None
            if delivery.channel == "push":
                device_id = _uuid(delivery.recipient_key)
                device = db.get(PushDevice, device_id) if device_id else None
                if not device or not device.enabled or device.user_id != user.id:
                    delivery.status = "suppressed"
                    delivery.last_error_code = "device_unavailable"
                    continue
                endpoint = device.endpoint_arn
            token = uuid.uuid4()
            delivery.lease_token = token
            delivery.lease_until = now + timedelta(seconds=settings.notification_lease_seconds)
            delivery.attempt_count += 1
            result.append(
                {
                    "delivery_id": str(delivery.id),
                    "notification_id": str(notification.id),
                    "user_id": str(user.id),
                    "channel": delivery.channel,
                    "recipient_key": delivery.recipient_key,
                    "email": user.email,
                    "endpoint_arn": endpoint,
                    "title": notification.title,
                    "body": notification.body,
                    "category": notification.category,
                    "attempt_count": delivery.attempt_count,
                    "lease_token": token,
                }
            )
    return result


def _finish_delivery(delivery: dict, *, error_code: str | None = None) -> bool:
    from crowd.config import settings
    from crowd.database import SessionLocal

    with SessionLocal.begin() as db:
        row = db.scalar(
            select(NotificationDelivery)
            .where(NotificationDelivery.id == uuid.UUID(delivery["delivery_id"]))
            .with_for_update()
        )
        if row is None or row.lease_token != delivery["lease_token"]:
            return False
        row.lease_token = None
        row.lease_until = None
        if error_code is None:
            row.status = "sent"
            row.sent_at = now_utc()
            row.last_error_code = None
        else:
            row.last_error_code = error_code
            if row.attempt_count >= settings.notification_max_attempts:
                row.status = "dead_lettered"
            else:
                row.next_attempt_at = now_utc() + timedelta(
                    seconds=min(
                        2 ** min(row.attempt_count - 1, 30),
                        settings.notification_max_backoff_seconds,
                    )
                )
        return True


def deliver_batch(ses, sns, batch_size: int = 50) -> tuple[int, int]:
    from crowd.config import settings

    deliveries = _claim_deliveries(batch_size)
    sent = failures = 0
    for delivery in deliveries:
        try:
            if delivery["channel"] == "email":
                if not settings.aws_ses_from_address:
                    raise RuntimeError("email_provider_not_configured")
                ses.send_email(
                    FromEmailAddress=settings.aws_ses_from_address,
                    Destination={"ToAddresses": [delivery["email"]]},
                    Content={
                        "Simple": {
                            "Subject": {"Data": delivery["title"], "Charset": "UTF-8"},
                            "Body": {"Text": {"Data": delivery["body"], "Charset": "UTF-8"}},
                        }
                    },
                    EmailTags=[
                        {"Name": "notification_id", "Value": delivery["notification_id"]},
                        {"Name": "category", "Value": delivery["category"]},
                    ],
                )
            else:
                message = {
                    "default": delivery["body"],
                    "APNS": json.dumps(
                        {"aps": {"alert": {"title": delivery["title"], "body": delivery["body"]}}}
                    ),
                    "APNS_SANDBOX": json.dumps(
                        {"aps": {"alert": {"title": delivery["title"], "body": delivery["body"]}}}
                    ),
                    "GCM": json.dumps(
                        {
                            "fcmV1Message": {
                                "message": {
                                    "notification": {
                                        "title": delivery["title"],
                                        "body": delivery["body"],
                                    }
                                }
                            }
                        }
                    ),
                }
                sns.publish(
                    TargetArn=delivery["endpoint_arn"],
                    Message=json.dumps(message),
                    MessageStructure="json",
                )
            if _finish_delivery(delivery):
                sent += 1
        except Exception as error:  # noqa: BLE001 - one provider failure must not block other users
            code = safe_provider_error(error)
            if _finish_delivery(delivery, error_code=code):
                failures += 1
    return sent, failures
