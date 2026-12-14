"""Standalone PostgreSQL-backed auction settlement worker."""

import asyncio
import logging
import signal
import socket
import uuid

from sqlalchemy import select

from crowd.config import settings
from crowd.database import SessionLocal
from crowd.models import WorkerHeartbeat, now_utc
from crowd.services import (
    close_due_auctions,
    expire_unpaid_orders,
    queue_ending_soon_events,
    queue_payment_reminders,
)
from crowd.verification import purge_retained_challenges

logger = logging.getLogger(__name__)


def settlement_tick(batch_size: int) -> int:
    """Claim and settle a bounded batch; the service methods use SKIP LOCKED."""
    with SessionLocal() as db:
        closed = close_due_auctions(db, limit=batch_size)
        expired = expire_unpaid_orders(db, limit=batch_size)
        ending_soon = queue_ending_soon_events(db, limit=batch_size)
        reminders = queue_payment_reminders(db, limit=batch_size)
        pruned = purge_retained_challenges(db)
        return closed + expired + ending_soon + reminders + pruned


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
                last_error_code="settlement_tick_failed" if failed else None,
            )
            db.add(heartbeat)
        else:
            heartbeat.last_tick_at = timestamp
            if failed:
                heartbeat.consecutive_failures += 1
                heartbeat.last_error_code = "settlement_tick_failed"
            else:
                heartbeat.last_success_at = timestamp
                heartbeat.processed_count += processed
                heartbeat.consecutive_failures = 0
                heartbeat.last_error_code = None


async def run_worker(
    stop_event: asyncio.Event,
    *,
    worker_name: str,
    poll_seconds: int | None = None,
    batch_size: int | None = None,
) -> None:
    interval = poll_seconds or settings.settlement_worker_poll_seconds
    limit = batch_size or settings.settlement_worker_batch_size
    logger.info(
        "Settlement worker %s started (interval=%ss batch=%s)", worker_name, interval, limit
    )
    while not stop_event.is_set():
        try:
            processed = await asyncio.to_thread(settlement_tick, limit)
            await asyncio.to_thread(record_heartbeat, worker_name, processed=processed)
        except Exception as error:  # noqa: BLE001 - isolate a failed tick so the worker can retry
            logger.error(
                "Settlement worker tick failed (%s); retrying on next interval",
                type(error).__name__,
            )
            try:
                await asyncio.to_thread(record_heartbeat, worker_name, failed=True)
            except Exception as heartbeat_error:  # noqa: BLE001 - heartbeat failures must not stop shutdown/retries
                logger.error(
                    "Could not persist settlement worker heartbeat (%s)",
                    type(heartbeat_error).__name__,
                )
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            pass
    logger.info("Settlement worker %s stopped", worker_name)


async def _run_from_cli() -> None:
    if settings.settlement_worker_enabled is False:
        raise RuntimeError("Set SETTLEMENT_WORKER_ENABLED=true for the worker process")
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            # Windows dev processes receive KeyboardInterrupt; Linux containers use handlers.
            pass
    hostname = socket.gethostname().replace(":", "-")[:32]
    worker_name = f"settlement-{hostname}-{uuid.uuid4().hex[:8]}"
    await run_worker(stop_event, worker_name=worker_name)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_run_from_cli())


if __name__ == "__main__":
    main()
