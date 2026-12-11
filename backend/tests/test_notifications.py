import hashlib
import json
import uuid
from datetime import timedelta

import pytest
from crowd import notifications
from crowd.config import settings
from crowd.database import SessionLocal
from crowd.main import app
from crowd.models import (
    Auction,
    AuctionStatus,
    Bid,
    Notification,
    NotificationDelivery,
    NotificationPreference,
    Order,
    OutboxEvent,
    PushDevice,
    User,
    Watchlist,
    now_utc,
)
from crowd.notification_worker import consume_batch
from crowd.security import create_access_token
from crowd.services import queue_ending_soon_events
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update


@pytest.fixture
def participants():
    users = [
        User(
            email=f"notification-{uuid.uuid4().hex}@example.com",
            password_hash="test-only-hash",
            display_name="Notifier",
            email_verified_at=now_utc(),
            phone_verified_at=now_utc(),
        )
        for _ in range(3)
    ]
    with SessionLocal.begin() as db:
        db.add_all(users)
        db.flush()
        auction = Auction(
            seller_id=users[0].id,
            title="Notification test auction",
            description="Fixture",
            category="collectibles",
            condition="good",
            image_urls=[],
            city="Mumbai",
            pincode="400001",
            starting_price_paise=10000,
            status=AuctionStatus.ACTIVE,
            start_at=now_utc() - timedelta(hours=1),
            end_at=now_utc() + timedelta(hours=1),
        )
        db.add(auction)
        db.flush()
        bids = [
            Bid(
                auction_id=auction.id,
                bidder_id=users[i].id,
                amount_paise=10000 * (i + 1),
                created_at=now_utc() + timedelta(seconds=i),
            )
            for i in (1, 2)
        ]
        db.add_all(bids)
    user_ids = [user.id for user in users]
    auction_id, current_bid_id = auction.id, bids[-1].id
    try:
        yield users, auction_id, current_bid_id
    finally:
        with SessionLocal.begin() as db:
            notification_ids = select(Notification.id).where(Notification.user_id.in_(user_ids))
            db.execute(
                delete(NotificationDelivery).where(
                    NotificationDelivery.notification_id.in_(notification_ids)
                )
            )
            db.execute(delete(Notification).where(Notification.user_id.in_(user_ids)))
            db.execute(
                delete(NotificationPreference).where(NotificationPreference.user_id.in_(user_ids))
            )
            db.execute(delete(PushDevice).where(PushDevice.user_id.in_(user_ids)))
            db.execute(delete(Bid).where(Bid.bidder_id.in_(user_ids)))
            db.execute(delete(Watchlist).where(Watchlist.user_id.in_(user_ids)))
            db.execute(delete(OutboxEvent).where(OutboxEvent.aggregate_id == auction_id))
            db.execute(delete(Order).where(Order.auction_id == auction_id))
            db.execute(delete(Auction).where(Auction.id == auction_id))
            db.execute(delete(User).where(User.id.in_(user_ids)))


@pytest.fixture(autouse=True)
def keep_preexisting_deliveries_untouched():
    with SessionLocal.begin() as db:
        pending_ids = list(
            db.scalars(
                select(NotificationDelivery.id).where(NotificationDelivery.status == "pending")
            )
        )
        if pending_ids:
            db.execute(
                update(NotificationDelivery)
                .where(NotificationDelivery.id.in_(pending_ids))
                .values(status="suppressed")
            )
    yield
    if pending_ids:
        with SessionLocal.begin() as db:
            db.execute(
                update(NotificationDelivery)
                .where(NotificationDelivery.id.in_(pending_ids))
                .values(status="pending")
            )


def test_event_is_deduped_and_email_opt_out_is_honored(participants):
    users, auction_id, bid_id = participants
    event = {
        "event_id": str(uuid.uuid4()),
        "topic": "auction.bid_placed",
        "aggregate_id": str(auction_id),
        "payload": {"bid_id": str(bid_id), "amount_paise": 99999999},
    }
    with SessionLocal.begin() as db:
        db.add(
            NotificationPreference(
                user_id=users[1].id,
                category="bidding",
                email_enabled=False,
                push_enabled=False,
                in_app_enabled=True,
            )
        )
    with SessionLocal.begin() as db:
        assert notifications.process_event(db, event) == 1
    with SessionLocal.begin() as db:
        assert notifications.process_event(db, event) == 0
        inbox = db.scalars(
            select(Notification).where(Notification.event_id == uuid.UUID(event["event_id"]))
        ).all()
        assert len(inbox) == 1
        assert inbox[0].user_id == users[1].id
        assert inbox[0].title == "You were outbid"
        assert "99999999" not in inbox[0].body
        assert (
            db.scalars(
                select(NotificationDelivery).where(
                    NotificationDelivery.notification_id == inbox[0].id
                )
            ).all()
            == []
        )


def test_payment_notice_remains_required_after_order_opt_out(participants):
    users, auction_id, _ = participants
    order_id = uuid.uuid4()
    with SessionLocal.begin() as db:
        db.add_all(
            [
                NotificationPreference(
                    user_id=users[1].id,
                    category="orders",
                    email_enabled=False,
                    push_enabled=False,
                    in_app_enabled=False,
                ),
                Order(
                    id=order_id,
                    auction_id=auction_id,
                    buyer_id=users[1].id,
                    seller_id=users[0].id,
                    item_price_paise=10000,
                    shipping_paise=0,
                    platform_fee_paise=0,
                    tax_paise=0,
                    total_paise=10000,
                    payment_deadline=now_utc() + timedelta(hours=1),
                ),
            ]
        )
    event = {
        "event_id": str(uuid.uuid4()),
        "topic": "order.paid",
        "aggregate_id": str(order_id),
        "payload": {"order_id": str(order_id)},
    }
    with SessionLocal.begin() as db:
        assert notifications.process_event(db, event) == 2
    with SessionLocal() as db:
        buyer_note = db.scalar(
            select(Notification).where(
                Notification.event_id == uuid.UUID(event["event_id"]),
                Notification.user_id == users[1].id,
            )
        )
        assert buyer_note and buyer_note.required
        delivery = db.scalar(
            select(NotificationDelivery).where(
                NotificationDelivery.notification_id == buyer_note.id,
                NotificationDelivery.channel == "email",
            )
        )
        assert delivery and delivery.status == "pending"


def test_delivery_checks_current_opt_out_before_sending(participants):
    users, _, _ = participants
    notification_id = uuid.uuid4()
    with SessionLocal.begin() as db:
        db.add(
            Notification(
                id=notification_id,
                event_id=uuid.uuid4(),
                user_id=users[1].id,
                category="bidding",
                title="You were outbid",
                body="A new bid was placed on an auction you bid on.",
            )
        )
        db.add(
            NotificationPreference(
                user_id=users[1].id,
                category="bidding",
                email_enabled=False,
                push_enabled=False,
                in_app_enabled=True,
            )
        )
        db.add(
            NotificationDelivery(
                notification_id=notification_id, channel="email", recipient_key="email"
            )
        )

    class Provider:
        def send_email(self, **kwargs):
            raise AssertionError("Opted-out email must not be sent")

    assert notifications.deliver_batch(Provider(), Provider()) == (0, 0)
    with SessionLocal() as db:
        row = db.scalar(
            select(NotificationDelivery).where(
                NotificationDelivery.notification_id == notification_id
            )
        )
        assert row and row.status == "suppressed"
        assert row.last_error_code == "user_opted_out"


def test_push_registration_stores_hash_instead_of_raw_device_token(participants, monkeypatch):
    users, _, _ = participants
    token = f"mobile-device-token-{uuid.uuid4().hex}"

    class Sns:
        def create_platform_endpoint(self, **kwargs):
            assert kwargs["Token"] == token
            return {"EndpointArn": "arn:aws:sns:ap-south-1:123456789012:endpoint/app/device"}

        def set_endpoint_attributes(self, **kwargs):
            assert kwargs["Attributes"]["Token"] == token

    monkeypatch.setattr(
        settings,
        "aws_sns_android_platform_arn",
        "arn:aws:sns:ap-south-1:123456789012:app/GCM/test",
    )
    with SessionLocal.begin() as db:
        notifications.register_push_device(db, users[1], "android", token, Sns())
    with SessionLocal() as db:
        device = db.scalar(select(PushDevice).where(PushDevice.user_id == users[1].id))
        assert device
        assert device.device_key == hashlib.sha256(token.encode()).hexdigest()
        assert token not in device.device_key


def test_notification_preferences_api_rejects_disabling_security(participants):
    users, _, _ = participants
    token = create_access_token(users[1])
    headers = {"Authorization": f"Bearer {token}"}
    with TestClient(app) as client:
        response = client.put(
            "/v1/me/notification-preferences",
            headers=headers,
            json={
                "category": "security",
                "email_enabled": False,
                "push_enabled": False,
                "in_app_enabled": False,
            },
        )
        assert response.status_code == 400
        saved = client.put(
            "/v1/me/notification-preferences",
            headers=headers,
            json={
                "category": "bidding",
                "email_enabled": False,
                "push_enabled": True,
                "in_app_enabled": True,
            },
        )
        assert saved.status_code == 200
        listed = client.get("/v1/me/notification-preferences", headers=headers)
        assert listed.status_code == 200
        preference = next(x for x in listed.json()["items"] if x["category"] == "bidding")
        assert preference["email_enabled"] is False


def test_ending_soon_event_is_deterministic_and_not_queued_twice(participants):
    users, auction_id, _ = participants
    with SessionLocal.begin() as db:
        auction = db.get(Auction, auction_id)
        auction.end_at = now_utc() + timedelta(minutes=5)
        db.add(Watchlist(user_id=users[1].id, auction_id=auction_id))
    with SessionLocal() as db:
        assert queue_ending_soon_events(db, limit=10) == 1
        assert queue_ending_soon_events(db, limit=10) == 0
        event = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.aggregate_id == auction_id,
                OutboxEvent.topic == "auction.ending_soon",
            )
        )
        assert event is not None
        event_data = {
            "event_id": str(event.id),
            "topic": event.topic,
            "aggregate_id": str(event.aggregate_id),
            "payload": event.payload,
        }
    with SessionLocal.begin() as db:
        assert notifications.process_event(db, event_data) == 2


def test_email_delivery_retry_failure_is_redacted_and_dead_lettered(participants, monkeypatch):
    users, _, _ = participants
    notification_id = uuid.uuid4()
    with SessionLocal.begin() as db:
        db.add(
            NotificationPreference(
                user_id=users[1].id,
                category="bidding",
                email_enabled=True,
                push_enabled=False,
                in_app_enabled=True,
            )
        )
        db.add(
            Notification(
                id=notification_id,
                event_id=uuid.uuid4(),
                user_id=users[1].id,
                category="bidding",
                title="You were outbid",
                body="A new bid was placed on an auction you bid on.",
            )
        )
        db.add(
            NotificationDelivery(
                notification_id=notification_id,
                channel="email",
                recipient_key="email",
            )
        )

    class SES:
        def send_email(self, **kwargs):
            error = RuntimeError("private address and credentials")
            error.response = {"Error": {"Code": "MailTransportFailure"}}
            raise error

    monkeypatch.setattr(settings, "aws_ses_from_address", "noreply@example.com")
    monkeypatch.setattr(settings, "notification_max_attempts", 1)
    assert notifications.deliver_batch(SES(), object(), batch_size=1) == (0, 1)
    with SessionLocal() as db:
        row = db.scalar(
            select(NotificationDelivery).where(
                NotificationDelivery.notification_id == notification_id
            )
        )
        assert row and row.status == "dead_lettered"
        assert row.attempt_count == 1
        assert row.last_error_code == "MailTransportFailure"
        assert "private address" not in row.last_error_code


def test_email_delivery_success_is_persisted(participants, monkeypatch):
    users, _, _ = participants
    notification_id = uuid.uuid4()
    with SessionLocal.begin() as db:
        db.add(
            NotificationPreference(
                user_id=users[1].id,
                category="bidding",
                email_enabled=True,
                push_enabled=False,
                in_app_enabled=True,
            )
        )
        db.add(
            Notification(
                id=notification_id,
                event_id=uuid.uuid4(),
                user_id=users[1].id,
                category="bidding",
                title="You were outbid",
                body="A new bid was placed on an auction you bid on.",
            )
        )
        db.add(
            NotificationDelivery(
                notification_id=notification_id,
                channel="email",
                recipient_key="email",
            )
        )

    sent = []

    class SES:
        def send_email(self, **kwargs):
            sent.append(kwargs)
            return {"MessageId": "ses-id"}

    monkeypatch.setattr(settings, "aws_ses_from_address", "noreply@example.com")
    assert notifications.deliver_batch(SES(), object(), batch_size=1) == (1, 0)
    assert sent[0]["Destination"] == {"ToAddresses": [users[1].email]}
    assert sent[0]["Content"]["Simple"]["Body"]["Text"]["Data"] == (
        "A new bid was placed on an auction you bid on."
    )
    with SessionLocal() as db:
        row = db.scalar(
            select(NotificationDelivery).where(
                NotificationDelivery.notification_id == notification_id
            )
        )
        assert row and row.status == "sent" and row.sent_at is not None


def test_sqs_message_is_acked_only_after_event_processing_commits():
    event = {
        "event_id": str(uuid.uuid4()),
        "topic": "unsupported.future_event",
        "aggregate_id": str(uuid.uuid4()),
        "payload": {},
    }

    class SQS:
        def __init__(self, body):
            self.body = body
            self.deleted = []

        def receive_message(self, **kwargs):
            return {"Messages": [{"ReceiptHandle": "receipt-1", "Body": json.dumps(self.body)}]}

        def delete_message(self, **kwargs):
            self.deleted.append(kwargs)

    valid_queue = SQS(event)
    assert consume_batch(valid_queue, "queue-url") == 1
    assert len(valid_queue.deleted) == 1
    invalid_queue = SQS({"event_id": "not-a-uuid"})
    assert consume_batch(invalid_queue, "queue-url") == 0
    assert invalid_queue.deleted == []
