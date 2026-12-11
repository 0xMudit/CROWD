"""Run a bounded, local-only contended-bidding load against CROWD."""

import argparse
import asyncio
import itertools
import json
import math
import os
import time
import uuid
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlparse

import httpx
from crowd.config import settings
from crowd.database import SessionLocal
from crowd.models import (
    Auction,
    AuctionStatus,
    Bid,
    IdempotencyRecord,
    OutboxEvent,
    User,
    now_utc,
)
from crowd.security import create_access_token
from sqlalchemy import delete, select


def _require_local_targets(api_base_url: str) -> None:
    api = urlparse(api_base_url)
    db = urlparse(settings.database_url)
    if api.hostname not in {"localhost", "127.0.0.1", "::1"} or api.port != 18000:
        raise SystemExit("Refusing non-local API target; use the isolated performance stack.")
    if (
        db.hostname not in {"localhost", "127.0.0.1", "::1"}
        or db.port != 55432
        or db.path != "/crowd_perf"
    ):
        raise SystemExit("DATABASE_URL must point to the isolated local crowd_perf database.")


def _percentile(values: list[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[index] * 1000, 2)


def _seed(
    users_count: int, auction_count: int
) -> tuple[str, list[tuple[str, str]], list[uuid.UUID]]:
    namespace = uuid.uuid4().hex[:12]
    now = now_utc()
    users = [
        User(
            id=uuid.uuid4(),
            email=f"perf-{namespace}-{index}@example.invalid",
            password_hash="performance-test-only-not-for-login",
            display_name=f"Perf Bidder {index}",
            phone_e164=f"+919{index:09d}",
            email_verified_at=now,
            phone_verified_at=now,
        )
        for index in range(users_count + 1)
    ]
    seller = users[0]
    seller.is_seller_verified = True
    auctions = [
        Auction(
            id=uuid.uuid4(),
            seller_id=seller.id,
            title=f"Performance auction {index}",
            description="Synthetic local load test fixture.",
            category="collectibles",
            condition="good",
            image_urls=[],
            city="Mumbai",
            pincode="400001",
            starting_price_paise=10_000,
            status=AuctionStatus.ACTIVE,
            start_at=now - timedelta(minutes=1),
            end_at=now + timedelta(hours=1),
        )
        for index in range(auction_count)
    ]
    with SessionLocal.begin() as db:
        db.add_all(users)
        db.flush()
        db.add_all(auctions)
    bidders = [(str(user.id), create_access_token(user)) for user in users[1:]]
    return namespace, bidders, [auction.id for auction in auctions]


def _verify_and_cleanup(namespace: str, auction_ids: list[uuid.UUID]) -> dict:
    with SessionLocal.begin() as db:
        rows = db.scalars(select(Auction).where(Auction.id.in_(auction_ids))).all()
        invariants = []
        bidder_ids = list(
            db.scalars(
                select(User.id).where(User.email.like(f"perf-{namespace}-%@example.invalid"))
            )
        )
        for auction in rows:
            bids = db.scalars(
                select(Bid)
                .where(Bid.auction_id == auction.id)
                .order_by(Bid.amount_paise.asc(), Bid.created_at.asc())
            ).all()
            amounts = [bid.amount_paise for bid in bids]
            increments_valid = all(
                current > previous for previous, current in itertools.pairwise(amounts)
            )
            leader = max(bids, key=lambda bid: bid.amount_paise, default=None)
            invariants.append(
                {
                    "auction_id": str(auction.id),
                    "bid_count": len(bids),
                    "strictly_increasing_bids": increments_valid,
                    "current_bid_matches_highest": auction.current_bid_paise
                    == (leader.amount_paise if leader else None),
                    "leader_matches_highest_bid": auction.leading_bidder_id
                    == (leader.bidder_id if leader else None),
                }
            )
        db.execute(delete(IdempotencyRecord).where(IdempotencyRecord.actor_id.in_(bidder_ids)))
        db.execute(delete(Bid).where(Bid.auction_id.in_(auction_ids)))
        db.execute(delete(OutboxEvent).where(OutboxEvent.aggregate_id.in_(auction_ids)))
        db.execute(delete(Auction).where(Auction.id.in_(auction_ids)))
        db.execute(delete(User).where(User.id.in_(bidder_ids)))
    return {
        "auctions": invariants,
        "all_invariants_hold": all(
            item["strictly_increasing_bids"]
            and item["current_bid_matches_highest"]
            and item["leader_matches_highest_bid"]
            for item in invariants
        ),
        "bid_count": sum(item["bid_count"] for item in invariants),
    }


async def _run_requests(
    base_url: str,
    bidders: list[tuple[str, str]],
    auction_ids: list[uuid.UUID],
    concurrency: int,
    max_attempts: int,
) -> tuple[list[float], dict[str, int], float]:
    semaphore = asyncio.Semaphore(concurrency)
    latencies: list[float] = []
    outcomes = {"accepted": 0, "conflict_retries": 0, "transport_retries": 0, "errors": 0}
    start = time.perf_counter()
    limits = httpx.Limits(
        max_connections=concurrency,
        max_keepalive_connections=concurrency,
    )
    timeout = httpx.Timeout(30.0, connect=5.0)
    async with httpx.AsyncClient(base_url=base_url, limits=limits, timeout=timeout) as client:

        async def place_one(index: int, user_id: str, token: str) -> None:
            auction_id = auction_ids[index % len(auction_ids)]
            headers = {
                "Authorization": f"Bearer {token}",
                "Idempotency-Key": f"perf-{uuid.uuid4().hex}",
            }
            amount = 10_000
            began = time.perf_counter()
            async with semaphore:
                for _ in range(max_attempts):
                    try:
                        response = await client.post(
                            f"/v1/auctions/{auction_id}/bids",
                            headers=headers,
                            json={"amount_paise": amount},
                        )
                    except httpx.HTTPError:
                        outcomes["transport_retries"] += 1
                        await asyncio.sleep(min(0.01 * (2 ** min(_, 5)), 0.25))
                        continue
                    if response.status_code == 201:
                        body = response.json()
                        if body.get("bid_id") and body.get("auction_id") == str(auction_id):
                            outcomes["accepted"] += 1
                            latencies.append(time.perf_counter() - began)
                        else:
                            outcomes["errors"] += 1
                        return
                    minimum = response.headers.get("X-Minimum-Bid-Paise")
                    if response.status_code == 409 and minimum:
                        outcomes["conflict_retries"] += 1
                        amount = max(amount, int(minimum))
                        continue
                    outcomes["errors"] += 1
                    return
                outcomes["errors"] += 1

        await asyncio.gather(
            *(place_one(index, user_id, token) for index, (user_id, token) in enumerate(bidders))
        )
    elapsed = time.perf_counter() - start
    return latencies, outcomes, elapsed


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--api-base-url", default=os.getenv("API_BASE_URL", "http://localhost:18000")
    )
    parser.add_argument("--users", type=int, default=100)
    parser.add_argument("--auctions", type=int, default=10)
    parser.add_argument("--concurrency", type=int, default=50)
    parser.add_argument("--max-attempts", type=int, default=250)
    args = parser.parse_args()
    _require_local_targets(args.api_base_url)
    if not 1 <= args.users <= 1000 or not 1 <= args.auctions <= 100:
        raise SystemExit("Use between 1-1000 bidders and 1-100 auctions.")
    if not 1 <= args.concurrency <= 250 or args.max_attempts < 1:
        raise SystemExit("Concurrency must be 1-250 and max-attempts must be positive.")

    async with httpx.AsyncClient(timeout=5) as health_client:
        health = await health_client.get(f"{args.api_base_url}/health/live")
    if health.status_code != 200:
        raise SystemExit(f"Local CROWD API is not healthy: HTTP {health.status_code}")

    namespace, bidders, auction_ids = _seed(args.users, args.auctions)
    try:
        latencies, outcomes, elapsed = await _run_requests(
            args.api_base_url,
            bidders,
            auction_ids,
            args.concurrency,
            args.max_attempts,
        )
        verification = _verify_and_cleanup(namespace, auction_ids)
    except BaseException:
        _verify_and_cleanup(namespace, auction_ids)
        raise

    report = {
        "topology": {
            "api": args.api_base_url,
            "database": "isolated local crowd_perf PostgreSQL 17",
            "bidders": args.users,
            "auctions": args.auctions,
            "max_in_flight_http_requests": args.concurrency,
        },
        "elapsed_seconds": round(elapsed, 3),
        "accepted_bid_throughput_per_second": round(outcomes["accepted"] / elapsed, 2)
        if elapsed
        else 0,
        "latency_ms": {
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
            "p99": _percentile(latencies, 0.99),
            "max": round(max(latencies, default=0) * 1000, 2),
        },
        "outcomes": outcomes,
        "invariant_verification": verification,
    }
    print(json.dumps(report, indent=2))
    if (
        not verification["all_invariants_hold"]
        or outcomes["errors"]
        or outcomes["accepted"] != args.users
    ):
        raise SystemExit("Load run failed; inspect the report and isolated performance stack.")
    results_dir = Path("performance/results")
    results_dir.mkdir(parents=True, exist_ok=True)
    path = results_dir / f"auction-load-{namespace}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Report saved to {path}")


if __name__ == "__main__":
    asyncio.run(main())
