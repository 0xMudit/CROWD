"""Populate the isolated practice marketplace, keeping previous orders intact."""
import os
from sqlalchemy import select

from crowd.database import SessionLocal
from crowd.models import User, now_utc
from crowd.practice import Batch, PUBLIC, generate
from crowd.security import hash_password

now = now_utc()
with SessionLocal.begin() as db:
    seller = db.scalar(select(User).where(User.email == "studio@example.com"))
    if not seller:
        seller = User(
            email="studio@example.com", display_name="Practice Studio",
            password_hash="disabled" if PUBLIC else hash_password(os.environ["STUDIO_PASSWORD"]),
            is_seller_verified=True, email_verified_at=now, phone_verified_at=now,
        )
        db.add(seller)
        db.flush()
    elif seller.phone_e164 or seller.display_name != "Practice Studio":
        raise SystemExit("Practice seller email is already in use")

    print(generate(db, seller, Batch(), replenish=True)["created"], "practice listings added")
