"""Lease transactional outbox rows and publish them to Amazon SQS Standard."""

import asyncio
import json
import logging
import re
import signal
import socket
import uuid
from datetime import timedelta

from sqlalchemy import select

from crowd.config import settings
from crowd.database import SessionLocal
from crowd.models import OutboxEvent, WorkerHeartbeat, now_utc

logger = logging.getLogger(__name__)


def _safe_error_code(error: Exception) -> str:
    response = getattr(error, "response", None)
    code = response.get("Error", {}).get("Code") if isinstance(response, dict) else None
    value = str(code or type(error).__name__)
    return re.sub(r"[^A-Za-z0-9_.-]", "_", value)[:48] or "publish_failed"


def claim_batch(batch_size: int) -> list[dict]:
    """Lease due rows in a short transaction, then publish without holding DB locks."""
    now = now_utc()
    claimed = []
    with SessionLocal.begin() as db:
        rows = db.scalars(
            select(OutboxEvent)
            .where(
                OutboxEvent.published_at.is_(None),
                OutboxEvent.dead_lettered_at.is_(None),
                OutboxEvent.next_attempt_at <= now,
                (OutboxEvent.lease_until.is_(None) | (OutboxEvent.lease_until < now)),
            )
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        ).all()
        for event in rows:
            token = uuid.uuid4()
            event.lease_token = token
            event.lease_until = now + timedelta(seconds=settings.outbox_lease_seconds)
            event.attempt_count += 1
            claimed.append(
                {
                    "id": str(event.id),
                    "topic": event.topic,
                    "aggregate_id": str(event.aggregate_id),
                    "payload": event.payload,
                    "created_at": event.created_at.isoformat()
                    if event.created_at
                    else now.isoformat(),
                    "attempt_count": event.attempt_count,
                    "lease_token": token,
                }
            )
    return claimed


def _finish_success(event: dict, message_id: str) -> bool:
    with SessionLocal.begin() as db:
        row = db.scalar(
            select(OutboxEvent).where(OutboxEvent.id == uuid.UUID(event["id"])).with_for_update()
        )
        if row is None or row.lease_token != event["lease_token"] or row.published_at is not None:
            return False
        row.published_at = now_utc()
        row.queue_message_id = message_id[:120]
        row.lease_token = None
        row.lease_until = None
        row.last_error_code = None
        return True


def _finish_failure(event: dict, error: Exception) -> bool:
    now = now_utc()
    error_code = _safe_error_code(error)
    with SessionLocal.begin() as db:
        row = db.scalar(
            select(OutboxEvent).where(OutboxEvent.id == uuid.UUID(event["id"])).with_for_update()
        )
        if row is None or row.lease_token != event["lease_token"] or row.published_at is not None:
            return False
        row.last_error_code = error_code
        row.lease_token = None
        row.lease_until = None
        if row.attempt_count >= settings.outbox_max_attempts:
            row.dead_lettered_at = now
        else:
            backoff = min(2 ** min(row.attempt_count - 1, 30), settings.outbox_max_backoff_seconds)
            row.next_attempt_at = now + timedelta(seconds=backoff)
        return True


def publish_tick(queue_client, batch_size: int | None = None) -> tuple[int, int]:
    """Publish one bounded batch. Returns (published, failed); exceptions are redacted."""
    events = claim_batch(batch_size or settings.outbox_publisher_batch_size)
    published = failed = 0
    for event in events:
        body = json.dumps(
            {
                "event_id": event["id"],
                "topic": event["topic"],
                "aggregate_id": event["aggregate_id"],
                "payload": event["payload"],
                "occurred_at": event["created_at"],
            },
            separators=(",", ":"),
            ensure_ascii=False,
        )
        try:
            response = queue_client.send_message(
                QueueUrl=settings.outbox_sqs_queue_url,
                MessageBody=body,
            )
            message_id = response.get("MessageId") if isinstance(response, dict) else None
            if not message_id:
                raise RuntimeError("sqs_message_id_missing")
            if _finish_success(event, str(message_id)):
                published += 1
        except Exception as error:  # noqa: BLE001 - isolate each row for the next retry
            logger.warning("Outbox publish failed (code=%s)", _safe_error_code(error))
            if _finish_failure(event, error):
                failed += 1
    return published, failed


def record_heartbeat(worker_name: str, *, processed: int = 0, failed: bool = False) -> None:
    timestamp = now_utc()
    with SessionLocal.begin() as db:
        heartbeat = db.scalar(
            select(WorkerHeartbeat)
            .where(WorkerHeartbeat.worker_name == worker_name)
            .with_for_update()
        )
        if heartbeat is None:
            heartbeat = WorkerHeartbeat(
                worker_name=worker_name,
                last_tick_at=timestamp,
                last_success_at=None if failed else timestamp,
                processed_count=processed,
                consecutive_failures=1 if failed else 0,
                last_error_code="outbox_publish_tick_failed" if failed else None,
            )
            db.add(heartbeat)
        else:
            heartbeat.last_tick_at = timestamp
            if failed:
                heartbeat.consecutive_failures += 1
                heartbeat.last_error_code = "outbox_publish_tick_failed"
            else:
                heartbeat.last_success_at = timestamp
                heartbeat.processed_count += processed
                heartbeat.consecutive_failures = 0
                heartbeat.last_error_code = None


async def run_worker(stop_event: asyncio.Event, *, worker_name: str) -> None:
    import boto3

    interval = settings.outbox_publisher_poll_seconds
    client = boto3.client("sqs", region_name=settings.aws_region)
    logger.info("Outbox publisher %s started (interval=%ss)", worker_name, interval)
    while not stop_event.is_set():
        try:
            published, failures = await asyncio.to_thread(publish_tick, client)
            await asyncio.to_thread(record_heartbeat, worker_name, processed=published)
            if failures:
                logger.warning("Outbox publisher deferred or dead-lettered %s events", failures)
        except Exception as error:  # noqa: BLE001 - keep process alive through transient DB errors
            logger.error("Outbox publisher tick failed (%s)", type(error).__name__)
            try:
                await asyncio.to_thread(record_heartbeat, worker_name, failed=True)
            except Exception as heartbeat_error:  # noqa: BLE001 - preserve shutdown/retry behavior
                logger.error(
                    "Could not persist outbox publisher heartbeat (%s)",
                    type(heartbeat_error).__name__,
                )
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            pass
    logger.info("Outbox publisher %s stopped", worker_name)


async def _run_from_cli() -> None:
    if not settings.run_outbox_publisher:
        raise RuntimeError("Set OUTBOX_PUBLISHER_ENABLED=true for the publisher process")
    if not settings.outbox_sqs_queue_url:
        raise RuntimeError("OUTBOX_SQS_QUEUE_URL is required for the publisher process")
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass
    hostname = socket.gethostname().replace(":", "-")[:32]
    name = f"outbox-{hostname}-{uuid.uuid4().hex[:8]}"
    await run_worker(stop_event, worker_name=name)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_run_from_cli())


if __name__ == "__main__":
    main()
