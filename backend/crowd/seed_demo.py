"""Repeatable development fixtures for the CROWD marketplace demo.

Run after database migrations with ``python -m crowd.seed_demo``. The command
refuses to operate outside APP_ENV=development and only touches its stable demo
accounts, auctions, and bids.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from crowd.config import settings
from crowd.database import SessionLocal
from crowd.models import Auction, AuctionStatus, Bid, User
from crowd.security import hash_password

DEMO_PASSWORD = "CrowdDemo!2026"
SELLER_ID = UUID("f2fe5260-44c0-4eea-8325-6d22a3c1d001")
BUYER_ID = UUID("f2fe5260-44c0-4eea-8325-6d22a3c1d002")
BUYER_TWO_ID = UUID("f2fe5260-44c0-4eea-8325-6d22a3c1d003")

AUCTION_IDS = [
    UUID("f2fe5260-44c0-4eea-8325-6d22a3c1d101"),
    UUID("f2fe5260-44c0-4eea-8325-6d22a3c1d102"),
    UUID("f2fe5260-44c0-4eea-8325-6d22a3c1d103"),
    UUID("f2fe5260-44c0-4eea-8325-6d22a3c1d104"),
    UUID("f2fe5260-44c0-4eea-8325-6d22a3c1d105"),
    UUID("f2fe5260-44c0-4eea-8325-6d22a3c1d106"),
]


def seed_demo_data(db: Session) -> None:
    """Upsert the named demo fixtures without changing unrelated marketplace data."""
    if settings.app_env.lower() != "development":
        raise RuntimeError("Demo data can only be seeded when APP_ENV=development")

    now = datetime.now(UTC).replace(microsecond=0)
    users = [
        (
            SELLER_ID,
            "seller@crowd.example.com",
            "Asha's Finds",
            "+919999990001",
            "Jaipur",
            "302001",
            True,
        ),
        (
            BUYER_ID,
            "buyer@crowd.example.com",
            "Kabir Mehta",
            "+919999990002",
            "Delhi",
            "110001",
            False,
        ),
        (
            BUYER_TWO_ID,
            "buyer2@crowd.example.com",
            "Mira Nair",
            "+919999990003",
            "Mumbai",
            "400001",
            False,
        ),
    ]
    # Reset only demo credentials, so each fresh seed run remains predictable.
    password_hash = hash_password(DEMO_PASSWORD)
    for user_id, email, name, phone, city, pincode, is_seller in users:
        user = db.scalar(select(User).where(User.id == user_id))
        if user is None:
            user = User(id=user_id, email=email)
            db.add(user)
        user.email = email
        user.password_hash = password_hash
        user.display_name = name
        user.phone_e164 = phone
        user.city = city
        user.pincode = pincode
        user.is_active = True
        user.is_seller_verified = is_seller
        user.email_verified_at = user.email_verified_at or now
        user.phone_verified_at = user.phone_verified_at or now

    db.flush()

    # Deleting these fixture bids before recreation keeps reruns deterministic,
    # and the fixed auction IDs ensure no buyer-created records are touched.
    db.execute(delete(Bid).where(Bid.auction_id.in_(AUCTION_IDS)))

    fixtures = [
        {
            "title": "Hand-painted blue pottery bowl",
            "description": "A Jaipur blue pottery serving bowl with a hand-painted floral pattern. Minor variations are part of its handmade finish.",
            "category": "art",
            "condition": "good",
            "city": "Jaipur",
            "pincode": "302001",
            "starting": 180000,
            "reserve": None,
            "status": AuctionStatus.ACTIVE,
            "start": now - timedelta(hours=2),
            "end": now + timedelta(days=2),
            "bids": [],
        },
        {
            "title": "Working 35mm film camera with case",
            "description": "A tested 35mm camera body with a clear viewfinder and a fitted carry case. Reserve has not yet been met.",
            "category": "collectibles",
            "condition": "good",
            "city": "Delhi",
            "pincode": "110001",
            "starting": 250000,
            "reserve": 500000,
            "status": AuctionStatus.ACTIVE,
            "start": now - timedelta(days=1),
            "end": now + timedelta(days=1),
            "bids": [(BUYER_ID, 250000), (BUYER_TWO_ID, 275000)],
        },
        {
            "title": "Vintage acoustic guitar",
            "description": "A well-kept acoustic guitar with a warm tone. Includes a padded gig bag and spare strings.",
            "category": "music",
            "condition": "good",
            "city": "Mumbai",
            "pincode": "400001",
            "starting": 600000,
            "reserve": 900000,
            "status": AuctionStatus.ACTIVE,
            "start": now - timedelta(hours=5),
            "end": now + timedelta(hours=8),
            "bids": [(BUYER_TWO_ID, 600000), (BUYER_ID, 650000), (BUYER_TWO_ID, 700000)],
        },
        {
            "title": "Handwoven cotton sari",
            "description": "An unused handwoven cotton sari in a deep indigo colour, stored in a clean, smoke-free home.",
            "category": "fashion",
            "condition": "new",
            "city": "Chennai",
            "pincode": "600001",
            "starting": 320000,
            "reserve": None,
            "status": AuctionStatus.DRAFT,
            "start": now + timedelta(hours=2),
            "end": now + timedelta(days=3),
            "bids": [],
        },
        {
            "title": "Brass table lamp, mid-century style",
            "description": "A brass table lamp with a rewired fitting. Shade not included; see the condition notes before bidding.",
            "category": "home",
            "condition": "fair",
            "city": "Kolkata",
            "pincode": "700001",
            "starting": 140000,
            "reserve": None,
            "status": AuctionStatus.CANCELLED,
            "start": now - timedelta(days=1),
            "end": now + timedelta(days=1),
            "bids": [],
        },
        {
            "title": "Mechanical wristwatch with original box",
            "description": "A pre-owned mechanical wristwatch with its original box. Service history is not available.",
            "category": "watches",
            "condition": "good",
            "city": "Bengaluru",
            "pincode": "560001",
            "starting": 1200000,
            "reserve": 1500000,
            "status": AuctionStatus.ENDED,
            "start": now - timedelta(days=5),
            "end": now - timedelta(hours=1),
            "bids": [(BUYER_ID, 1200000), (BUYER_TWO_ID, 1500000)],
        },
    ]

    for auction_id, fixture in zip(AUCTION_IDS, fixtures, strict=True):
        bids = fixture.pop("bids")
        auction = db.get(Auction, auction_id)
        if auction is None:
            auction = Auction(
                id=auction_id,
                seller_id=SELLER_ID,
                title=fixture["title"],
                description=fixture["description"],
                category=fixture["category"],
                condition=fixture["condition"],
                image_urls=[],
                city=fixture["city"],
                pincode=fixture["pincode"],
                starting_price_paise=fixture["starting"],
                start_at=fixture["start"],
                end_at=fixture["end"],
            )
            db.add(auction)
        auction.seller_id = SELLER_ID
        auction.title = fixture["title"]
        auction.description = fixture["description"]
        auction.category = fixture["category"]
        auction.condition = fixture["condition"]
        auction.image_urls = []
        auction.city = fixture["city"]
        auction.pincode = fixture["pincode"]
        auction.starting_price_paise = fixture["starting"]
        auction.reserve_price_paise = fixture["reserve"]
        auction.current_bid_paise = bids[-1][1] if bids else None
        auction.leading_bidder_id = bids[-1][0] if bids else None
        auction.status = fixture["status"]
        auction.start_at = fixture["start"]
        auction.end_at = fixture["end"]
        auction.extension_count = 0
        auction.max_extensions = 3
        db.flush()
        for bidder_id, amount in bids:
            db.add(Bid(auction_id=auction_id, bidder_id=bidder_id, amount_paise=amount))


def main() -> None:
    if settings.app_env.lower() != "development":
        raise SystemExit("Refusing to seed demo data: APP_ENV must be development")
    with SessionLocal.begin() as db:
        seed_demo_data(db)
    print("CROWD demo data is ready. See README.md for local demo accounts.")


if __name__ == "__main__":
    main()
