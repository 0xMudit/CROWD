import json
import uuid
from datetime import timedelta

import pytest
from crowd import outbox_publisher
from crowd.config import settings
from crowd.database import SessionLocal
from crowd.models import OutboxEvent, now_utc
from sqlalchemy import select, update


@pytest.fixture(autouse=True)
def isolate_pending_events():
    """Keep pre-existing local outbox work out of fake-queue integration tests."""
    with SessionLocal.begin() as db:
        pending_ids = list(
            db.scalars(
                select(OutboxEvent.id).where(
                    OutboxEvent.published_at.is_(None), OutboxEvent.dead_lettered_at.is_(None)
                )
            )
        )
        if pending_ids:
            db.execute(
                update(OutboxEvent)
                .where(OutboxEvent.id.in_(pending_ids))
                .values(published_at=now_utc())
            )
    yield
    with SessionLocal.begin() as db:
        db.execute(
            update(OutboxEvent)
            .where(OutboxEvent.id.in_(pending_ids or []))
            .values(published_at=None)
        )


def _event() -> uuid.UUID:
    event_id = uuid.uuid4()
    with SessionLocal.begin() as db:
        db.add(
            OutboxEvent(
                id=event_id,
                topic="auction.test",
                aggregate_id=uuid.uuid4(),
                payload={"auction_id": str(uuid.uuid4())},
                next_attempt_at=now_utc() - timedelta(minutes=1),
            )
        )
    return event_id


def _read_and_delete(event_id: uuid.UUID) -> OutboxEvent:
    with SessionLocal() as db:
        event = db.scalar(select(OutboxEvent).where(OutboxEvent.id == event_id))
        assert event is not None
        db.expunge(event)
        return event


def test_publisher_records_success_and_message_contains_stable_event_id(monkeypatch):
    event_id = _event()
    sent = []

    class Queue:
        def send_message(self, **kwargs):
            sent.append(kwargs)
            return {"MessageId": "sqs-message-1"}

    monkeypatch.setattr(settings, "outbox_sqs_queue_url", "https://sqs.example/queue")
    published, failed = outbox_publisher.publish_tick(Queue(), 100)
    assert published >= 1 and failed == 0
    event = _read_and_delete(event_id)
    try:
        body = next(
            json.loads(message["MessageBody"])
            for message in sent
            if json.loads(message["MessageBody"])["event_id"] == str(event_id)
        )
        assert body["event_id"] == str(event_id)
        assert body["topic"] == "auction.test"
        assert event.published_at is not None
        assert event.queue_message_id == "sqs-message-1"
        assert event.attempt_count == 1
        assert event.lease_token is None and event.lease_until is None
    finally:
        with SessionLocal.begin() as db:
            db.query(OutboxEvent).filter_by(id=event_id).delete()


def test_transient_send_failure_schedules_retry_and_stores_no_exception_text(monkeypatch):
    event_id = _event()

    class Queue:
        def send_message(self, **kwargs):
            error = RuntimeError("contains private endpoint and credentials")
            error.response = {"Error": {"Code": "ServiceUnavailable"}}
            raise error

    monkeypatch.setattr(settings, "outbox_sqs_queue_url", "https://sqs.example/queue")
    monkeypatch.setattr(settings, "outbox_max_attempts", 4)
    published, failed = outbox_publisher.publish_tick(Queue(), 100)
    assert published == 0 and failed >= 1
    event = _read_and_delete(event_id)
    try:
        assert event.attempt_count == 1
        assert event.published_at is None and event.dead_lettered_at is None
        assert event.next_attempt_at is not None
        assert event.next_attempt_at > event.created_at
        assert event.last_error_code == "ServiceUnavailable"
        assert event.lease_token is None and event.lease_until is None
        assert "private endpoint" not in repr(event.last_error_code)
    finally:
        with SessionLocal.begin() as db:
            db.query(OutboxEvent).filter_by(id=event_id).delete()


def test_exhausted_publish_attempt_becomes_visible_dead_letter(monkeypatch):
    event_id = _event()

    class Queue:
        def send_message(self, **kwargs):
            raise TimeoutError("secret diagnostic")

    monkeypatch.setattr(settings, "outbox_sqs_queue_url", "https://sqs.example/queue")
    monkeypatch.setattr(settings, "outbox_max_attempts", 1)
    published, failed = outbox_publisher.publish_tick(Queue(), 100)
    assert published == 0 and failed >= 1
    event = _read_and_delete(event_id)
    try:
        assert event.attempt_count == 1
        assert event.dead_lettered_at is not None
        assert event.last_error_code == "TimeoutError"
        assert event.published_at is None
    finally:
        with SessionLocal.begin() as db:
            db.query(OutboxEvent).filter_by(id=event_id).delete()


def test_queue_outage_recovers_after_backoff_and_publishes_same_event(monkeypatch):
    event_id = _event()
    attempts = 0

    class Queue:
        def send_message(self, **kwargs):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                error = RuntimeError("local queue outage")
                error.response = {"Error": {"Code": "ServiceUnavailable"}}
                raise error
            return {"MessageId": "recovered-message"}

    monkeypatch.setattr(settings, "outbox_sqs_queue_url", "https://sqs.example/queue")
    monkeypatch.setattr(settings, "outbox_max_attempts", 3)
    queue = Queue()
    _, first_failures = outbox_publisher.publish_tick(queue, 100)
    assert first_failures >= 1
    with SessionLocal.begin() as db:
        row = db.get(OutboxEvent, event_id)
        row.next_attempt_at = now_utc() - timedelta(minutes=1)
    published, _ = outbox_publisher.publish_tick(queue, 100)
    assert published >= 1
    event = _read_and_delete(event_id)
    try:
        assert event.published_at is not None
        assert event.attempt_count == 2
        assert event.queue_message_id == "recovered-message"
    finally:
        with SessionLocal.begin() as db:
            db.query(OutboxEvent).filter_by(id=event_id).delete()
