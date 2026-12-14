"""Public practice storefronts. Only the follower can read their subscriptions."""
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response
from sqlalchemy import func, select, text

from crowd.community import DB, Viewer, private
from crowd.models import Auction, AuctionStatus, Order, OrderStatus, SellerReview, User, now_utc

router = APIRouter(prefix="/v1/community")
completed = (OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED)


def seller_for(db, seller_id):
    seller = db.get(User, seller_id)
    if not seller or not seller.is_active or (seller.demo_role != "seller" and seller.email != "studio@example.com"):
        raise HTTPException(404, "This seller is unavailable.")
    return seller


def count_followers(db, seller_id):
    return db.scalar(text("SELECT count(*) FROM seller_follows WHERE seller_id=:id"),dict(id=seller_id))


def profile(db, seller_id, page):
    seller = seller_for(db, seller_id)
    now = now_utc()
    active = (Auction.status == AuctionStatus.ACTIVE) & (Auction.end_at > now)
    available = (Auction.seller_id==seller_id, Auction.visibility=="visible", Auction.start_at<=now,
                 Auction.status.in_([AuctionStatus.ACTIVE, AuctionStatus.ENDED]))
    total,live = db.execute(select(func.count(Auction.id),func.count(Auction.id).filter(active)).where(*available)).one()
    orders = select(Order.id).join(Auction,Order.auction_id==Auction.id).where(
        Order.seller_id==seller_id, Order.status.in_(completed), Auction.visibility=="visible")
    sales=db.scalar(select(func.count()).select_from(orders.subquery()))
    reviews=(select(SellerReview,Auction.title,Auction.id).join(Order,SellerReview.order_id==Order.id)
             .join(Auction,Order.auction_id==Auction.id).where(
                SellerReview.seller_id==seller_id,SellerReview.status=="published",
                Order.seller_id==seller_id, Order.buyer_id==SellerReview.buyer_id,
                Order.status.in_(completed),Auction.visibility=="visible"))
    groups=reviews.subquery()
    ratings=dict(db.execute(select(groups.c.rating,func.count()).group_by(groups.c.rating)).all())
    count=sum(ratings.values())
    rows=db.execute(reviews.order_by(SellerReview.created_at.desc(),SellerReview.id.desc())
                    .offset((page-1)*10).limit(10)).all()
    return dict(seller_id=seller.id,display_name=seller.display_name,city=seller.city,joined=seller.created_at,
        is_seller_verified=False,studio=seller.email=="studio@example.com",completed_sales_count=sales,
        followers=count_followers(db,seller_id),active=live,ended=total-live,rating_count=count,
        average_rating=round(sum(k*v for k,v in ratings.items())/count,1) if count else None,
        distribution=[ratings.get(i,0) for i in range(5,0,-1)],
        reviews=[dict(id=r.id,rating=r.rating,auction_id=lot,auction_title=title,review_text=r.review_text,
                      created_at=r.created_at,reviewer_label="Practice buyer") for r,title,lot in rows])


@router.get("/store/{seller_id}")
def listings(seller_id:uuid.UUID,db:DB,state:Literal["active","ended"]="active",
             q:str=Query(default="",max_length=100),page:int=Query(default=1,ge=1,le=100000)):
    seller_for(db,seller_id)
    now=now_utc()
    live=(Auction.status==AuctionStatus.ACTIVE)&(Auction.end_at>now)
    stmt=select(Auction).where(Auction.seller_id==seller_id,Auction.visibility=="visible",Auction.start_at<=now,
        Auction.status.in_([AuctionStatus.ACTIVE,AuctionStatus.ENDED]),live if state=="active" else ~live)
    if q.strip():
        stmt=stmt.where(func.lower(Auction.title).contains(q.lower().strip(),autoescape=True))
    total=db.scalar(select(func.count()).select_from(stmt.subquery()))
    order=Auction.end_at.asc() if state=="active" else Auction.end_at.desc()
    rows=db.scalars(stmt.order_by(order,Auction.id).offset((page-1)*12).limit(12)).all()
    return dict(total=total,items=[dict(id=a.id,title=a.title,city=a.city,condition=a.condition,
        image=a.image_urls[0] if a.image_urls else "",end_at=a.end_at,
        price=a.current_bid_paise or a.starting_price_paise,has_bid=a.current_bid_paise is not None) for a in rows])


@router.get("/following")
def following(db:DB,user:Viewer,response:Response,page:int=Query(default=1,ge=1,le=100000)):
    private(response)
    rows=db.execute(text("""SELECT u.id,u.display_name FROM seller_follows f JOIN users u ON f.seller_id=u.id
      WHERE f.follower_id=:me AND u.is_active AND (u.demo_role='seller' OR u.email='studio@example.com')
      ORDER BY f.created_at DESC,u.id LIMIT 13 OFFSET :offset"""),dict(me=user.id,offset=(page-1)*12)).mappings().all()
    return dict(items=[dict(r) for r in rows[:12]],more=len(rows)>12)


@router.get("/follow/{seller_id}")
def status(seller_id:uuid.UUID,db:DB,user:Viewer,response:Response):
    private(response)
    subscribed=db.scalar(text("SELECT 1 FROM seller_follows WHERE follower_id=:me AND seller_id=:seller"),
                         dict(me=user.id,seller=seller_id))
    return dict(following=bool(subscribed))


@router.put("/follow/{seller_id}")
def follow(seller_id:uuid.UUID,db:DB,user:Viewer,response:Response,enabled:bool):
    private(response)
    seller_for(db,seller_id)
    if seller_id==user.id:
        raise HTTPException(409,"You cannot follow yourself.")
    db.execute(text("INSERT INTO seller_follows(follower_id,seller_id) VALUES (:me,:seller) ON CONFLICT DO NOTHING"
                    if enabled else "DELETE FROM seller_follows WHERE follower_id=:me AND seller_id=:seller"),
               dict(me=user.id,seller=seller_id))
    followers=count_followers(db,seller_id)
    db.commit()
    return dict(following=enabled,followers=followers)


@router.get("/direct/{seller_id}")
def direct(seller_id:uuid.UUID,db:DB,user:Viewer,response:Response):
    private(response)
    seller=seller_for(db,seller_id)
    if seller.id==user.id or seller.email=="studio@example.com":
        raise HTTPException(403,"Choose a member’s seller profile to chat.")
    key=db.scalar(text("SELECT id FROM conversations WHERE auction_id IS NULL AND seller=:seller AND buyer=:me"),
                  dict(seller=seller_id,me=user.id))
    return dict(id=key,peer=seller.display_name)
