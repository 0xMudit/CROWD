"""Populate the isolated practice marketplace, keeping previous orders intact."""
import os
from datetime import timedelta

from sqlalchemy import select

from crowd.config import settings
from crowd.database import SessionLocal
from crowd.models import Auction, AuctionStatus, User, now_utc
from crowd.security import hash_password

if not (
    settings.simulate_checkout
    and settings.app_env == "development"
    and "@db:5432/crowd" in settings.database_url
):
    raise SystemExit("Only the local beta stack supports practice auctions")

lots = [
    ("Hand-painted Jaipur vase", "art", "Jaipur", "302001", 75000, 10),
    ("Vintage mechanical watch", "watches", "Mumbai", "400001", 320050, 240),
    ("Acoustic guitar with case", "music", "Pune", "411001", 550000, 1440),
]
now = now_utc()
with SessionLocal.begin() as db:
    seller = db.scalar(select(User).where(User.email == "studio@example.com"))
    if not seller:
        seller = User(
            email="studio@example.com", display_name="Practice Studio",
            password_hash=hash_password(os.environ["STUDIO_PASSWORD"]),
            is_seller_verified=True, email_verified_at=now, phone_verified_at=now,
        )
        db.add(seller)
        db.flush()
    elif seller.phone_e164 or seller.display_name != "Practice Studio":
        raise SystemExit("Practice seller email is already in use")

    for title, category, city, pin, price, minutes in lots:
        if db.scalar(select(Auction.id).where(
            Auction.seller_id == seller.id, Auction.title == title,
            Auction.status == AuctionStatus.ACTIVE, Auction.end_at > now,
        )):
            continue
        db.add(Auction(
            seller_id=seller.id, title=title,
            description="Practice listing for bidding and checkout. No physical item will ship.",
            category=category, city=city, pincode=pin, condition="good",
            starting_price_paise=price, status=AuctionStatus.ACTIVE,
            start_at=now - timedelta(hours=1), end_at=now + timedelta(minutes=minutes),
        ))
