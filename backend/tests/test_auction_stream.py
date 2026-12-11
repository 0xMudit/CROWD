import asyncio
import uuid
from datetime import timedelta

import pytest
from crowd import auction_stream
from crowd.config import settings
from crowd.database import SessionLocal
from crowd.models import Auction, AuctionStatus, OutboxEvent, User, now_utc
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import delete


@pytest.fixture
def live_auction():
    user = User(
        email=f"stream-{uuid.uuid4().hex}@example.com",
        password_hash="test-only-hash",
        display_name="Stream Seller",
    )
    auction_id = uuid.uuid4()
    with SessionLocal.begin() as db:
        db.add(user)
        db.flush()
        db.add(
            Auction(
                id=auction_id,
                seller_id=user.id,
                title="Stream test auction",
                description="Fixture",
                category="collectibles",
                condition="good",
                image_urls=[],
                city="Mumbai",
                pincode="400001",
                starting_price_paise=10000,
                current_bid_paise=15000,
                leading_bidder_id=None,
                status=AuctionStatus.ACTIVE,
                start_at=now_utc() - timedelta(minutes=1),
                end_at=now_utc() + timedelta(minutes=5),
            )
        )
    try:
        yield auction_id
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(OutboxEvent).where(OutboxEvent.aggregate_id == auction_id))
            db.execute(delete(Auction).where(Auction.id == auction_id))
            db.execute(delete(User).where(User.id == user.id))


class ConnectedRequest:
    async def is_disconnected(self):
        return True


def test_initial_connection_emits_redacted_snapshot_and_releases_capacity(live_auction):
    response = auction_stream.create_auction_stream(ConnectedRequest(), live_auction, None)
    assert response.media_type == "text/event-stream"
    assert response.headers["cache-control"] == "no-cache, no-transform"

    async def read_first_event():
        iterator = response.body_iterator
        first = await anext(iterator)
        await iterator.aclose()
        return first

    first = asyncio.run(read_first_event())
    text = first.decode() if isinstance(first, bytes) else first
    assert "event: snapshot" in text
    assert str(live_auction) in text
    assert "current_bid_paise" in text
    assert "Stream Seller" not in text
    assert "leading_bidder_id" not in text


def test_published_bid_event_is_sanitized_and_replayable(live_auction):
    event_id = uuid.uuid4()
    bid_id = uuid.uuid4()
    now = now_utc()
    with SessionLocal.begin() as db:
        db.add(
            OutboxEvent(
                id=event_id,
                topic="auction.bid_placed",
                aggregate_id=live_auction,
                payload={
                    "bid_id": str(bid_id),
                    "bidder_id": str(uuid.uuid4()),
                    "amount_paise": 25000,
                    "end_at": (now + timedelta(minutes=7)).isoformat(),
                    "extension_count": 1,
                    "extended": True,
                },
                created_at=now,
                published_at=now,
            )
        )
    cursor = auction_stream._cursor_for_auction(live_auction, event_id)
    assert cursor == (now, event_id)
    events = auction_stream._next_events(live_auction, None)
    assert len(events) == 1
    event_type, data = auction_stream._event_data(live_auction, events[0])
    assert event_type == "auction_extended"
    assert data["current_bid_paise"] == 25000
    assert data["extension_count"] == 1
    assert "bid_id" not in data and "bidder_id" not in data
    assert "payload" not in data
    assert auction_stream._next_events(live_auction, cursor) == []


def test_invalid_cursor_falls_back_to_snapshot(live_auction):
    assert auction_stream._parse_cursor("garbage") is None
    snapshot, cursor = auction_stream._snapshot_and_cursor(live_auction)
    assert snapshot and snapshot["auction_id"] == str(live_auction)
    assert cursor is None


def test_stream_connections_are_bounded(monkeypatch, live_auction):
    monkeypatch.setattr(settings, "auction_stream_max_connections", 0)
    with pytest.raises(HTTPException) as error:
        auction_stream.create_auction_stream(ConnectedRequest(), live_auction, None)
    assert error.value.status_code == 503
    assert error.value.headers["Retry-After"] == "5"


def test_public_sse_route_emits_snapshot_without_authentication(live_auction):
    from crowd.main import app

    with (
        TestClient(app) as client,
        client.stream("GET", f"/v1/auctions/{live_auction}/stream") as response,
    ):
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        first_line = next(response.iter_lines())
        assert first_line == "event: snapshot"
