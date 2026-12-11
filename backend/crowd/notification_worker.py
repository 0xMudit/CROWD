"""Consume outbox SQS events and dispatch preference-aware notifications."""

import asyncio
import json
import logging
import signal
import socket
import uuid

from sqlalchemy import select

from crowd.config import settings
from crowd.database import SessionLocal
from crowd.models import WorkerHeartbeat, now_utc
from crowd.notifications import deliver_batch, process_event

logger = logging.getLogger(__name__)


def consume_batch(sqs, queue_url: str) -> int:
    response = sqs.receive_message(
        QueueUrl=queue_url,
        MaxNumberOfMessages=10,
        WaitTimeSeconds=20,
        VisibilityTimeout=max(30, settings.notification_lease_seconds),
    )
    processed = 0
    for message in response.get("Messages", []):
        receipt = message.get("ReceiptHandle")
        try:
            body = json.loads(message.get("Body", ""))
            with SessionLocal.begin() as db:
                process_event(db, body)
            if receipt:
                sqs.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt)
                processed += 1
        except Exception as error:  # noqa: BLE001 - leave invalid/failed messages for SQS redrive
            logger.warning("Notification event processing failed (%s)", type(error).__name__)
    return processed


def notification_tick(sqs, ses, sns, queue_url: str) -> int:
    consumed = consume_batch(sqs, queue_url)
    sent, failures = deliver_batch(ses, sns, settings.notification_delivery_batch_size)
    if failures:
        logger.warning("Notification delivery failed for %s channel attempts", failures)
    return consumed + sent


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
                last_error_code="notification_tick_failed" if failed else None,
            )
            db.add(heartbeat)
        else:
            heartbeat.last_tick_at = timestamp
            if failed:
                heartbeat.consecutive_failures += 1
                heartbeat.last_error_code = "notification_tick_failed"
            else:
                heartbeat.last_success_at = timestamp
                heartbeat.processed_count += processed
                heartbeat.consecutive_failures = 0
                heartbeat.last_error_code = None


async def run_worker(stop_event: asyncio.Event, *, worker_name: str) -> None:
    import boto3

    if not settings.outbox_sqs_queue_url:
        raise RuntimeError("OUTBOX_SQS_QUEUE_URL is required for the notification worker")
    sqs = boto3.client("sqs", region_name=settings.aws_region)
    ses = boto3.client("sesv2", region_name=settings.aws_region)
    sns = boto3.client("sns", region_name=settings.aws_region)
    interval = settings.notification_worker_poll_seconds
    while not stop_event.is_set():
        try:
            processed = await asyncio.to_thread(
                notification_tick, sqs, ses, sns, settings.outbox_sqs_queue_url
            )
            await asyncio.to_thread(record_heartbeat, worker_name, processed=processed)
        except Exception as error:  # noqa: BLE001 - retry transient infrastructure failures
            logger.error("Notification worker tick failed (%s)", type(error).__name__)
            try:
                await asyncio.to_thread(record_heartbeat, worker_name, failed=True)
            except Exception as heartbeat_error:  # noqa: BLE001 - keep process alive for shutdown
                logger.error(
                    "Could not persist notification worker heartbeat (%s)",
                    type(heartbeat_error).__name__,
                )
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            pass


async def _run_from_cli() -> None:
    if not settings.outbox_sqs_queue_url:
        raise RuntimeError("OUTBOX_SQS_QUEUE_URL is required for the notification worker")
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass
    hostname = socket.gethostname().replace(":", "-")[:32]
    name = f"notifications-{hostname}-{uuid.uuid4().hex[:8]}"
    await run_worker(stop_event, worker_name=name)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_run_from_cli())


if __name__ == "__main__":
    main()
