"""Entrypoint for the isolated practice databases only."""

import re
import secrets
import uuid
from datetime import timedelta
from typing import Literal

from faker import Faker
from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from crowd.config import settings
from crowd.database import SessionLocal, get_db
from crowd.main import app, simulate_payment, simulation_available
from crowd.models import Auction, AuctionStatus, Bid, Order, OrderStatus, User, now_utc
from crowd.security import create_access_token, current_user
from crowd.services import next_bid_paise

PUBLIC = settings.app_env == "practice"
if not (
    (PUBLIC or simulation_available())
    and settings.simulate_checkout
    and not settings.cashfree_client_id
    and not settings.cashfree_client_secret
    and settings.database_url.endswith("@db:5432/" + ("practice" if PUBLIC else "crowd"))
):
    raise RuntimeError("Practice mode requires a dedicated sandbox database")

LOTS = [
    ("Hand-painted Jaipur vase", "art", "vase.jpg", 750, 10),
    ("Vintage mechanical watch", "watches", "watch.jpg", 3200, 240),
    ("Acoustic guitar with case", "music", "guitar.jpg", 5500, 1440),
    ("Studio headphones", "electronics", "headphones.jpg", 1800, 14),
    ("Red running shoes", "fashion", "shoes.jpg", 2450, 25),
    ("Digital camera with lens", "electronics", "camera.jpg", 18400, 38),
    ("Lounge chair", "home", "chair.jpg", 3800, 55),
    ("Vintage vinyl collection", "collectibles", "vinyl.jpg", 1200, 68),
    ("Outdoor basketball", "sports", "ball.jpg", 890, 90),
    ("Abstract wall art", "art", "art.jpg", 4600, 110),
    ("Road bicycle", "sports", "bike.jpg", 9800, 155),
    ("Leather shoulder bag", "fashion", "bag.jpg", 2100, 320),
    ("Cricket ball", "sports", "142.webp", 450, 360),
    ("Desk lamp", "home", "47.webp", 900, 660),
    ("Family tree picture frame", "collectibles", "44.webp", 780, 790),
    ("Wireless earbuds", "electronics", "100.webp", 3400, 980),
]
CITIES = [
    ("Jaipur", "302001"),
    ("Mumbai", "400001"),
    ("Pune", "411001"),
    ("Delhi", "110001"),
    ("Chennai", "600001"),
    ("Bengaluru", "560001"),
    ("Kolkata", "700001"),
    ("Hyderabad", "500001"),
]


class Batch(BaseModel):
    count: int = Field(default=8, ge=1, le=32)
    category: str | None = Field(default=None, max_length=40)
    scenario: Literal["mixed", "live", "ending", "scheduled", "reserve"] = "mixed"
    seed: int | None = Field(default=None, ge=0, le=2147483647)


def generate(db: Session, seller: User, batch: Batch, *, replenish=False):
    fake = Faker("en_IN")
    fake.seed_instance(batch.seed)
    choices = [lot for lot in LOTS if not batch.category or lot[1] == batch.category]
    if not choices:
        raise HTTPException(422, "Unknown category")
    db.execute(select(func.pg_advisory_xact_lock(672991)))
    now = now_utc()
    ids = []
    for index in range(len(LOTS) if replenish else batch.count):
        title, category, image, rupees, minutes = (
            LOTS[index] if replenish else fake.random_element(choices)
        )
        url = "/practice/" + image
        if replenish:
            existing = db.scalar(
                select(Auction).where(
                    Auction.seller_id == seller.id,
                    Auction.title == title,
                    Auction.status == AuctionStatus.ACTIVE,
                    Auction.end_at > now,
                )
            )
            if existing:
                if not existing.image_urls:
                    existing.image_urls = [url]
                continue
        city, pin = CITIES[index % len(CITIES)] if replenish else fake.random_element(CITIES)
        scenario = "live" if replenish else batch.scenario
        if scenario == "mixed":
            scenario = fake.random_element(["live", "ending", "scheduled", "reserve"])
        start = now - timedelta(hours=1)
        if scenario == "scheduled":
            start = now + timedelta(minutes=15)
            minutes = max(minutes, 90)
        elif scenario == "ending" or (replenish and index == 0 and PUBLIC):
            minutes = 3
        price = rupees * 100 if replenish else fake.random_int(5, 15) * rupees * 10
        lot = Auction(
            seller_id=seller.id,
            title=title if replenish else f"{title} · {city}",
            description=f"Practice auction in {city}. No money or goods change hands.",
            category=category,
            city=city,
            pincode=pin,
            image_urls=[url],
            condition=fake.random_element(["new", "like_new", "good", "fair"]),
            starting_price_paise=price,
            status=AuctionStatus.ACTIVE,
            reserve_price_paise=price * 2 if scenario == "reserve" else None,
            start_at=start,
            end_at=now + timedelta(minutes=minutes),
        )
        db.add(lot)
        db.flush()
        ids.append(str(lot.id))
        if scenario == "scheduled" or (replenish and index == 0):
            continue
        for n in range(fake.random_int(0, 3)):
            bidder = db.scalar(select(User).where(User.email == f"sample{n}@example.invalid"))
            if not bidder:
                bidder = User(
                    email=f"sample{n}@example.invalid",
                    display_name=fake.name()[:80],
                    is_active=False,
                    password_hash="disabled",
                )
                db.add(bidder)
                db.flush()
            lot.current_bid_paise = next_bid_paise(lot)
            lot.leading_bidder_id = bidder.id
            db.add(
                Bid(
                    auction_id=lot.id,
                    bidder_id=bidder.id,
                    amount_paise=lot.current_bid_paise,
                    created_at=now - timedelta(minutes=4 - n),
                )
            )
    db.commit()
    return {"created": len(ids), "auction_ids": ids}


if not PUBLIC:

    @app.post("/v1/practice/seed", status_code=201)
    def seed(batch: Batch, db: Session = Depends(get_db), user: User = Depends(current_user)):
        if user.email != "studio@example.com" or user.phone_e164 or not user.is_seller_verified:
            raise HTTPException(403, "Practice studio only")
        return generate(db, user, batch)
else:

    @app.post("/v1/practice/guest")
    def guest(db: Session = Depends(get_db)):
        key = uuid.uuid4().hex
        now = now_utc()
        user = User(
            display_name="Guest " + key[:6],
            email=f"{key}@example.invalid",
            password_hash=secrets.token_hex(32),
            email_verified_at=now,
            phone_verified_at=now,
        )
        db.add(user)
        db.commit()
        return {"access_token": create_access_token(user)}

    READ = re.compile(
        r"/v1/(discovery/search|discovery/similar/[a-f0-9-]{36}|categories|me(/(watchlist|bids|orders))?|auctions(/[a-f0-9-]{36}(/bids)?)?"
        r"|sellers/[a-f0-9-]{36}|orders/[a-f0-9-]{36}/checkout-summary)"
    )
    WRITE = {
        "POST": re.compile(
            r"/v1/(practice/guest|auctions/[a-f0-9-]{36}/bids|practice/pay/[a-f0-9-]{36})"
        ),
        "PUT": re.compile(r"/v1/auctions/[a-f0-9-]{36}/watchlist"),
        "DELETE": re.compile(r"/v1/auctions/[a-f0-9-]{36}/watchlist"),
        "GET": READ,
    }

    @app.middleware("http")
    async def practice_only(request: Request, call_next):
        if request.url.path == "/health/ready" and request.method == "GET":
            with SessionLocal() as db:
                db.execute(select(1))
            return JSONResponse({"status": "ready"})
        allowed = WRITE.get(request.method)
        if not allowed or not allowed.fullmatch(request.scope["path"]):
            return JSONResponse({"detail": "Not available in practice mode"}, status_code=404)
        return await call_next(request)

    @app.post("/v1/practice/pay/{order_id}")
    def practice_pay(
        order_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(current_user)
    ):
        order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
        if not order or order.buyer_id != user.id:
            raise HTTPException(404, "Order not found")
        if order.status == OrderStatus.AWAITING_PAYMENT:
            order.shipping_name = "Practice buyer"
            order.shipping_phone_e164 = "+910000000000"
            order.shipping_address = "Simulated delivery only"
            order.shipping_city = "Jaipur"
            order.shipping_pincode = "302001"
        return simulate_payment(order_id, db, user)
