"""Public practice deployment. Never mount the full marketplace app alone."""
import os,sys,time,threading
from pathlib import Path
from urllib.parse import parse_qs
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"backend"))
os.environ.update(APP_ENV="practice", SIMULATE_CHECKOUT="true",ALLOW_DEV_VERIFICATION_CODES="false",SETTLEMENT_WORKER_ENABLED="false",OUTBOX_PUBLISHER_ENABLED="false",JWT_ACCESS_TTL_MINUTES="180",CORS_ORIGINS="",DATABASE_URL=os.environ["CROWD_DATABASE_URL"])
from crowd.practice import app as practice, generate, Batch, LOTS
from crowd.models import User, Auction, AuctionStatus, now_utc
from crowd.database import SessionLocal
from crowd.services import close_due_auctions, expire_unpaid_orders
from sqlalchemy import select,func
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from fastapi import FastAPI

mutex=threading.Lock()
last=0
def tick(force):
    global last
    with mutex:
        if not force and time.monotonic()-last<10:return
        with SessionLocal() as db:
            close_due_auctions(db,limit=64)
            expire_unpaid_orders(db,limit=64)
            if db.scalar(select(func.count()).select_from(Auction).join(User,User.id==Auction.seller_id).where(User.email=="studio@example.com",Auction.status==AuctionStatus.ACTIVE,Auction.end_at>now_utc()))<len(LOTS):
                db.execute(select(func.pg_advisory_xact_lock(672991)))
                seller=db.scalar(select(User).where(User.email=="studio@example.com"))
                if not seller:
                    seller=User(email="studio@example.com",display_name="Practice Studio",password_hash="disabled",is_seller_verified=True,email_verified_at=now_utc(),phone_verified_at=now_utc())
                    db.add(seller)
                    db.flush()
                generate(db,seller,Batch(),replenish=True)
        last=time.monotonic()

app=FastAPI(openapi_url=None,docs_url=None,redoc_url=None)
@app.middleware("http")
async def dispatch(request,call_next):
    scope=request.scope
    route=scope["path"]
    if route.startswith("/api/"):
        route="/"+parse_qs(scope["query_string"].decode()).get("crowdroute",[""])[0].lstrip("/")
        scope["path"]=route
        scope["raw_path"]=route.encode()
    if route in ("/v1/community/demo","/v1/auctions","/v1/me/orders","/v1/discovery/seller","/v1/practice/listings"):
        await run_in_threadpool(tick,route=="/v1/me/orders")
    return await call_next(request)
app.mount("/",practice)
