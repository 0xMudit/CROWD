"""Entrypoint for the isolated practice databases only."""

import hashlib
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
    and settings.database_url.startswith("postgresql+psycopg://crowd_runtime.") and PUBLIC
):
    raise RuntimeError("Practice mode requires a dedicated sandbox database")

LOTS = [
    ("Blue ceramic dinner set", "art", "vase.jpg", 750, 10),
    ("Vintage mechanical watch", "watches", "watch.jpg", 3200, 240),
    ("Acoustic guitar with case", "music", "guitar.jpg", 5500, 1440),
    ("Studio headphones", "electronics", "headphones.jpg", 1800, 14),
    ("Red running shoes", "fashion", "shoes.jpg", 2450, 25),
    ("Digital camera with lens", "electronics", "camera.jpg", 18400, 38),
    ("Lounge chair", "home", "chair.jpg", 3800, 55),
    ("Vintage vinyl collection", "collectibles", "vinyl.jpg", 1200, 68),
    ("Outdoor basketball", "sports", "ball.jpg", 890, 90),
    ("Floral wall art", "art", "art.jpg", 4600, 110),
    ("Road bicycle", "sports", "bike.jpg", 9800, 155),
    ("Leather shoulder bag", "fashion", "bag.jpg", 2100, 320),
    ("Cricket ball", "sports", "142.webp", 450, 360),
    ("Desk lamp", "home", "47.webp", 900, 660),
    ("Family tree picture frame", "collectibles", "44.webp", 780, 790),
    ("Wireless earbuds", "electronics", "100.webp", 3400, 980),
    ("Smartphone 128GB", "electronics", "market-smartphone.jpg", 14990, 70),
    ("Gaming laptop", "electronics", "market-laptop.jpg", 38990, 95),
    ("Fitness smartwatch", "watches", "market-smartwatch.jpg", 2400, 32),
    ("Android tablet", "electronics", "market-tablet.jpg", 8500, 81),
    ("Portable Bluetooth speaker", "electronics", "market-bluetooth-speaker.jpg", 1250, 110),
    ("Action camera", "electronics", "market-action-camera.jpg", 5200, 78),
    ("Denim jacket", "fashion", "market-denim-jacket.jpg", 1150, 48),
    ("Leather tote bag", "fashion", "market-leather-bag.jpg", 1350, 125),
    ("Polarized sunglasses", "fashion", "market-sunglasses.jpg", 790, 210),
    ("Modern leather sofa", "home", "market-sofa.jpg", 14500, 155),
    ("Non-stick cookware set", "home", "market-cookware.jpg", 2200, 185),
    ("Adjustable dumbbell set", "sports", "market-dumbbells.jpg", 3150, 115),
    ("Non-slip yoga mat", "sports", "market-yoga-mat.jpg", 650, 35),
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

    from crowd.wallet import router
    app.include_router(router)
    from crowd.community import router as community, Product, clean, save_photos, reserve_space
    app.include_router(community)
    from crowd.storefront import router as storefront
    app.include_router(storefront)

    @app.post("/v1/practice/guest")
    def guest(role:Literal["buyer","seller","admin"]="buyer",db: Session = Depends(get_db)):
        key = uuid.uuid4().hex
        now = now_utc()
        user = User(
            demo_role=role,display_name=role.title()+" "+key[:6],
            email=f"{key}@example.invalid",
            password_hash=secrets.token_hex(32),
            email_verified_at=now,
            phone_verified_at=now,
        )
        db.add(user)
        db.commit()
        return {"access_token": create_access_token(user)}

    @app.post("/v1/practice/upgrade")
    def upgrade(user:User=Depends(current_user),db:Session=Depends(get_db)):
        if user.demo_role not in ("buyer","seller"):
            raise HTTPException(403,"Buyer account required")
        user.demo_role="seller"
        user.display_name="Seller "+user.id.hex[:6]
        db.commit()
        return {"role":"seller"}

    @app.post("/v1/practice/key")
    def key(user:User=Depends(current_user),db:Session=Depends(get_db)):
        if user.wallet_address: raise HTTPException(403,"Sign in with your wallet")
        token=secrets.token_urlsafe(32)
        user.resume_hash=hashlib.sha256(token.encode()).hexdigest()
        db.commit()
        return {"code":token}

    class Access(BaseModel):
        code:str=Field(min_length=40,max_length=60)

    @app.post("/v1/practice/resume")
    def resume(body:Access,db:Session=Depends(get_db)):
        user=db.scalar(select(User).where(User.wallet_address.is_(None),User.resume_hash==hashlib.sha256(body.code.encode()).hexdigest(),User.is_active.is_(True),User.demo_role.in_(["buyer","seller"])))
        if not user: raise HTTPException(401,"This demo key is invalid or has been replaced.")
        return {"access_token":create_access_token(user)}

    @app.get("/v1/practice/catalog")
    def catalog():
        return {"items":[{"title":title,"category":category,"image":"/practice/"+photo,"price":price} for title,category,photo,price,_ in LOTS]}

    class Listing(BaseModel):
        item:int|None=Field(default=None,ge=0,lt=len(LOTS))
        product:Product|None=None
        relist:uuid.UUID|None=None
        price:int=Field(ge=200,le=75000)
        condition:Literal["new","like_new","good","fair","collectible"]
        minutes:Literal[3,15,60]

    @app.post("/v1/practice/listings")
    def publish(data:Listing,user:User=Depends(current_user),db:Session=Depends(get_db)):
        if user.demo_role!="seller":raise HTTPException(403,"Become a seller to publish")
        db.execute(select(User.id).where(User.id==user.id).with_for_update())
        now=now_utc()
        if db.scalar(select(func.count()).select_from(Auction).where(Auction.seller_id==user.id,Auction.created_at>now-timedelta(hours=1)))>=3:
            raise HTTPException(429,"Three practice lots per hour. Try again later.")
        if sum(v is not None for v in (data.item,data.product,data.relist))!=1:
            raise HTTPException(422,"Choose one product")
        if data.product:
            prod=data.product
            title,city,description=clean(prod.title,4),clean(prod.city,2),clean(prod.description,10)
            category=prod.category
            if category not in {x[1] for x in LOTS}:
                raise HTTPException(422,"Choose a valid category")
            pin="000000"
            photos=[]
        elif data.relist:
            old=db.scalar(select(Auction).where(Auction.id==data.relist,Auction.seller_id==user.id,Auction.visibility=="visible",
                                                 Auction.status.in_([AuctionStatus.CANCELLED,AuctionStatus.ENDED])))
            if not old or not old.image_urls or not old.image_urls[0].startswith("/v1/community/photos/"):
                raise HTTPException(409,"Only your closed custom listings can be relisted here.")
            title,city,description,category,pin=old.title,old.city,old.description,old.category,old.pincode
            photos=[]
        else:
            title,category,image,_,_=LOTS[data.item]
            city,pin=CITIES[data.item%len(CITIES)]
            title+=" · "+city
            description="Seller demo listing. Practice bids only. No goods or money change hands."
            photos=["/practice/"+image]
        a=Auction(seller_id=user.id,title=title,category=category,city=city,pincode=pin,description=description,
                  condition=data.condition,image_urls=photos,starting_price_paise=data.price*100,status=AuctionStatus.ACTIVE,
                  start_at=now,end_at=now+timedelta(minutes=data.minutes))
        db.add(a)
        if data.product:
            save_photos(db,a,data.product)
        if data.relist:
            from sqlalchemy import text
            reserve_space(db,db.scalar(text("SELECT coalesce(sum(octet_length(content)),0) FROM product_photos WHERE auction_id=:id"),dict(id=old.id)))
            db.flush()
            urls=[]
            for url in old.image_urls:
                key=uuid.uuid4()
                result=db.execute(text("""INSERT INTO product_photos(id,auction_id,content)
                    SELECT :id,:lot,content FROM product_photos WHERE id=:old AND auction_id=:owner"""),
                    dict(id=key,lot=a.id,old=uuid.UUID(url.rsplit("/",1)[1]),owner=old.id))
                if result.rowcount!=1:raise HTTPException(409,"Could not restore photo")
                urls.append("/v1/community/photos/"+str(key))
            a.image_urls=urls
        db.commit()
        return {"id":a.id}

    class Change(BaseModel):
        action: Literal["cancel","price"]
        price: int | None = Field(default=None, ge=200, le=75000)

    @app.post("/v1/practice/listings/{lot_id}")
    def manage(lot_id:uuid.UUID, data:Change, user:User=Depends(current_user), db:Session=Depends(get_db)):
        if user.demo_role!="seller":
            raise HTTPException(403,"Seller account required")
        lot=db.scalar(select(Auction).where(Auction.id==lot_id,Auction.seller_id==user.id).with_for_update())
        if not lot:
            raise HTTPException(404,"Listing unavailable")
        if lot.status!=AuctionStatus.ACTIVE or lot.end_at<=now_utc() or lot.current_bid_paise is not None:
            raise HTTPException(409,"Only open auctions without bids can change.")
        if data.action=="cancel":
            lot.status=AuctionStatus.CANCELLED
        elif data.price is not None:
            lot.starting_price_paise=data.price*100
        else:
            raise HTTPException(422,"Enter a starting price.")
        db.commit()
        return {"id":lot_id}

    @app.get("/v1/practice/listings")
    def listings(page:int=0,user:User=Depends(current_user),db:Session=Depends(get_db)):
        if user.demo_role!="seller":raise HTTPException(403,"Seller account required")
        q=(select(Auction,Order.status).outerjoin(Order,Order.auction_id==Auction.id)
           .where(Auction.seller_id==user.id).order_by(Auction.created_at.desc(),Auction.id)
           .offset(max(0,page)*12).limit(13))
        rows=db.execute(q).all()
        items=[]
        for a,order in rows[:12]:
            status=a.status.value
            if status=="active" and a.end_at<=now_utc(): status="ended"
            image=(a.image_urls or [""])[0]
            items.append(dict(title=a.title,id=a.id,category=a.category,end_at=a.end_at,status=status,image=image,
                order=order.value if order else None,condition=a.condition,
                bid=a.current_bid_paise is not None,start=a.starting_price_paise,
                price=a.current_bid_paise or a.starting_price_paise))
        return {"items":items,"more":len(rows)>12}

    READ = re.compile(
        r"/v1/(community/(following|demo|inbox|(?:follow|store|direct|photos|messages|existing)/[a-f0-9-]{36})|practice/(catalog|listings)|discovery/(picks|seller|review)|discovery/search|discovery/similar/[a-f0-9-]{36}|categories|me(/(watchlist|bids|orders))?|auctions(/[a-f0-9-]{36}(/bids)?)?"
        r"|sellers/[a-f0-9-]{36}|orders/[a-f0-9-]{36}/checkout-summary)"
    )
    WRITE = {
        "POST": re.compile(
            r"/v1/(orders/[a-f0-9-]{36}/seller-review|seller-reviews/[a-f0-9-]{36}/reports|community/(send|read|block|report)|wallet/(challenge|verify)|practice/(listings/[a-f0-9-]{36}|guest|key|resume|upgrade|listings)|discovery/(visual|forecast|(views|opened)/[a-f0-9-]{36})|auctions/[a-f0-9-]{36}/bids|practice/pay/[a-f0-9-]{36})"
        ),
        "PUT": re.compile(r"/v1/(community/follow/[a-f0-9-]{36}|discovery/preferences|auctions/[a-f0-9-]{36}/watchlist)"),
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
