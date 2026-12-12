"""Read-only, resumable SSE stream over published auction outbox events."""

import asyncio
import json
import threading
import uuid

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select, tuple_

from crowd.config import settings
from crowd.database import SessionLocal
from crowd.models import Auction, OutboxEvent, now_utc

AUCTION_TOPICS = {
    "auction.published",
    "auction.bid_placed",
    "auction.ending_soon",
    "auction.ended",
}

_connection_lock = threading.Lock()
_connection_count = 0
_auction_connections: dict[uuid.UUID, int] = {}


def _parse_cursor(value: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(value) if value else None
    except (ValueError, TypeError, AttributeError):
        return None


def _auction_state(auction: Auction) -> dict:
    return {
        "auction_id": str(auction.id),
        "current_bid_paise": auction.current_bid_paise,
        "leader_status": "has_leading_bidder" if auction.leading_bidder_id else "no_leading_bidder",
        "end_at": auction.end_at.isoformat(),
        "extension_count": auction.extension_count,
        "status": auction.status.value,
    }


def _event_data(auction_id: uuid.UUID, event: OutboxEvent) -> tuple[str, dict]:
    payload = event.payload if isinstance(event.payload, dict) else {}
    with SessionLocal() as db:
        auction = db.get(Auction, auction_id)
        if auction is None or auction.visibility != "visible":
            return "auction_ended", {"auction_id": str(auction_id), "status": "ended"}
        data = _auction_state(auction)
    if event.topic == "auction.bid_placed":
        amount = payload.get("amount_paise")
        if isinstance(amount, int) and not isinstance(amount, bool) and amount > 0:
            data["current_bid_paise"] = amount
        event_type = "auction_extended" if payload.get("extended") is True else "bid_accepted"
        event_end_at = payload.get("end_at")
        if isinstance(event_end_at, str):
            data["end_at"] = event_end_at
        extensions = payload.get("extension_count")
        if isinstance(extensions, int) and extensions >= 0:
            data["extension_count"] = extensions
    elif event.topic == "auction.ended":
        event_type = "auction_ended"
        data["status"] = "ended"
    elif event.topic == "auction.ending_soon":
        event_type = "auction_ending_soon"
    else:
        event_type = "auction_published"
    return event_type, data


def _snapshot_and_cursor(auction_id: uuid.UUID) -> tuple[dict | None, tuple | None]:
    with SessionLocal() as db:
        latest = db.scalar(
            select(OutboxEvent)
            .where(
                OutboxEvent.aggregate_id == auction_id,
                OutboxEvent.topic.in_(AUCTION_TOPICS),
                OutboxEvent.published_at.is_not(None),
            )
            .order_by(OutboxEvent.created_at.desc(), OutboxEvent.id.desc())
            .limit(1)
        )
        cursor = (latest.created_at, latest.id) if latest else None
        auction = db.get(Auction, auction_id)
        if auction is None or auction.visibility != "visible":
            return None, None
        return _auction_state(auction), cursor


def _cursor_for_auction(auction_id: uuid.UUID, cursor_id: uuid.UUID) -> tuple | None:
    with SessionLocal() as db:
        event = db.scalar(
            select(OutboxEvent).where(
                OutboxEvent.id == cursor_id,
                OutboxEvent.aggregate_id == auction_id,
                OutboxEvent.topic.in_(AUCTION_TOPICS),
                OutboxEvent.published_at.is_not(None),
            )
        )
        return (event.created_at, event.id) if event else None


def _next_events(auction_id: uuid.UUID, cursor: tuple | None) -> list[OutboxEvent]:
    with SessionLocal() as db:
        query = select(OutboxEvent).where(
            OutboxEvent.aggregate_id == auction_id,
            OutboxEvent.topic.in_(AUCTION_TOPICS),
            OutboxEvent.published_at.is_not(None),
        )
        if cursor:
            query = query.where(tuple_(OutboxEvent.created_at, OutboxEvent.id) > cursor)
        rows = db.scalars(query.order_by(OutboxEvent.created_at, OutboxEvent.id).limit(100)).all()
        result = []
        for row in rows:
            db.expunge(row)
            result.append(row)
        return result


def _sse(event: str, data: dict, event_id: uuid.UUID | None = None) -> str:
    prefix = f"id: {event_id}\n" if event_id else ""
    return f"{prefix}event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n"


def create_auction_stream(
    request: Request, auction_id: uuid.UUID, last_event_id: str | None
) -> StreamingResponse:
    global _connection_count
    with _connection_lock:
        per_auction = _auction_connections.get(auction_id, 0)
        if (
            _connection_count >= settings.auction_stream_max_connections
            or per_auction >= settings.auction_stream_max_per_auction
        ):
            raise HTTPException(
                503, "Auction live stream capacity reached", headers={"Retry-After": "5"}
            )
        _connection_count += 1
        _auction_connections[auction_id] = per_auction + 1

    async def stream():
        global _connection_count
        try:
            cursor_id = _parse_cursor(last_event_id)
            cursor = _cursor_for_auction(auction_id, cursor_id) if cursor_id else None
            if cursor is None:
                snapshot, cursor = await asyncio.to_thread(_snapshot_and_cursor, auction_id)
                if snapshot is None:
                    return
                yield _sse("snapshot", snapshot, cursor[1] if cursor else None)
            yield "retry: 3000\n\n"
            last_heartbeat = asyncio.get_running_loop().time()
            while not await request.is_disconnected():
                events = await asyncio.to_thread(_next_events, auction_id, cursor)
                for event in events:
                    event_type, data = await asyncio.to_thread(_event_data, auction_id, event)
                    yield _sse(event_type, data, event.id)
                    cursor = (event.created_at, event.id)
                now = asyncio.get_running_loop().time()
                if not events and now - last_heartbeat >= settings.auction_stream_heartbeat_seconds:
                    yield f": heartbeat {now_utc().isoformat()}\n\n"
                    last_heartbeat = now
                if len(events) < 100:
                    await asyncio.sleep(settings.auction_stream_poll_seconds)
        finally:
            with _connection_lock:
                _connection_count -= 1
                remaining = _auction_connections.get(auction_id, 1) - 1
                if remaining:
                    _auction_connections[auction_id] = remaining
                else:
                    _auction_connections.pop(auction_id, None)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
