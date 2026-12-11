import asyncio
import uuid

from crowd import worker
from crowd.database import SessionLocal
from crowd.models import WorkerHeartbeat
from sqlalchemy import select


def test_standalone_worker_ticks_records_progress_and_shuts_down(monkeypatch):
    calls = []
    monkeypatch.setattr(worker, "settlement_tick", lambda batch: 7)
    monkeypatch.setattr(
        worker,
        "record_heartbeat",
        lambda name, **values: calls.append((name, values)),
    )

    async def scenario():
        stop = asyncio.Event()
        task = asyncio.create_task(
            worker.run_worker(stop, worker_name="settlement-test", poll_seconds=60, batch_size=12)
        )
        for _ in range(100):
            if calls:
                break
            await asyncio.sleep(0.01)
        assert calls == [("settlement-test", {"processed": 7})]
        stop.set()
        await asyncio.wait_for(task, timeout=1)

    asyncio.run(scenario())


def test_worker_retries_after_tick_failure_and_records_redacted_error(monkeypatch):
    calls = []
    attempts = 0

    def tick(batch):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("private connection information")
        return 2

    monkeypatch.setattr(worker, "settlement_tick", tick)
    monkeypatch.setattr(
        worker,
        "record_heartbeat",
        lambda name, **values: calls.append((name, values)),
    )

    async def scenario():
        stop = asyncio.Event()
        task = asyncio.create_task(
            worker.run_worker(stop, worker_name="settlement-test", poll_seconds=1, batch_size=10)
        )
        for _ in range(300):
            if len(calls) >= 2:
                break
            await asyncio.sleep(0.01)
        stop.set()
        await asyncio.wait_for(task, timeout=1)

    asyncio.run(scenario())
    assert calls[0] == ("settlement-test", {"failed": True})
    assert calls[1] == ("settlement-test", {"processed": 2})
    assert "private connection information" not in repr(calls)


def test_worker_heartbeat_counts_success_and_hides_error_details():
    worker_name = f"settlement-test-{uuid.uuid4().hex}"
    worker.record_heartbeat(worker_name, processed=3)
    worker.record_heartbeat(worker_name, failed=True)
    try:
        with SessionLocal() as db:
            heartbeat = db.scalar(
                select(WorkerHeartbeat).where(WorkerHeartbeat.worker_name == worker_name)
            )
            assert heartbeat is not None
            assert heartbeat.processed_count == 3
            assert heartbeat.consecutive_failures == 1
            assert heartbeat.last_error_code == "settlement_tick_failed"
            assert heartbeat.last_success_at is not None
    finally:
        with SessionLocal.begin() as db:
            db.query(WorkerHeartbeat).filter_by(worker_name=worker_name).delete()
