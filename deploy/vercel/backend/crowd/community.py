"""Seller media and listing conversations in the isolated practice deployment."""
import base64
import binascii
import io
import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from PIL import Image, ImageOps
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from crowd.database import get_db
from crowd.models import Auction, AuctionStatus, User, now_utc
from crowd.security import current_user
from crowd.services import next_bid_paise

router = APIRouter(prefix="/v1/community")
DB = Annotated[Session, Depends(get_db)]
Viewer = Annotated[User, Depends(current_user)]


def clean(value, minimum=1):
    value = " ".join(value.split())
    if len(value) < minimum or re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", value):
        raise HTTPException(422, "Check the length and characters in your text.")
    if re.search(r"(?i)https?://|www\.|upi:|[\w.+-]+@[\w.-]+|(?:\d[\s().+-]*){10}", value):
        raise HTTPException(422, "Leave out links, payment details and contact information.")
    return value


class Product(BaseModel):
    title: str = Field(min_length=4, max_length=100)
    description: str = Field(min_length=10, max_length=1500)
    city: str = Field(min_length=2, max_length=60)
    category: str = Field(max_length=40)
    photos: list[Annotated[str, Field(max_length=720000)]] = Field(min_length=1,max_length=3)


def photo_bytes(value: str):
    try:
        raw = base64.b64decode(value,validate=True)
        with Image.open(io.BytesIO(raw),formats=["JPEG","PNG","WEBP"]) as original:
            if getattr(original,"is_animated",False) or original.width*original.height>4_000_000 or min(original.size)<80:
                raise ValueError
            picture = ImageOps.exif_transpose(original).convert("RGB")
            picture.info.clear()
            for size,quality in [(1024,80),(800,67),(640,55)]:
                picture.thumbnail((size,size))
                target = io.BytesIO()
                picture.save(target,format="WEBP",quality=quality,method=3)
                if target.tell()<=230000:
                    return target.getvalue()
    except (ValueError, OSError, Image.DecompressionBombError, binascii.Error, SyntaxError,OverflowError):
        pass
    raise HTTPException(422,"Invalid photo. Use a clear, still JPEG, PNG or WebP at least 80 pixels on each side.")


def reserve_space(db, size):
    db.execute(text("SELECT pg_advisory_xact_lock(7206213)"))
    used=db.scalar(text("SELECT coalesce(sum(octet_length(content)),0) FROM product_photos"))
    if used+size>40_000_000:
        raise HTTPException(507,"Practice photo storage is full. Use a sample listing for now.")


def save_photos(db, auction, product):
    images = [photo_bytes(value) for value in product.photos]
    reserve_space(db,sum(map(len,images)))
    urls=[]
    db.flush()
    for image in images:
        key=uuid.uuid4()
        db.execute(text("INSERT INTO product_photos(id,auction_id,content) VALUES (:key,:auction,:data)"),
                   dict(key=key,auction=auction.id,data=image))
        urls.append("/v1/community/photos/"+str(key))
    auction.image_urls=urls


@router.get("/photos/{key}")
def product_photo(key:uuid.UUID,db:DB):
    data=db.scalar(text("""SELECT p.content FROM product_photos p JOIN auctions a ON a.id=p.auction_id
        WHERE p.id=:key AND a.visibility='visible' AND a.status IN ('ACTIVE','ENDED')"""),dict(key=key))
    if not data:
        raise HTTPException(404,"Photo unavailable")
    return Response(bytes(data),media_type="image/webp",headers={"Cache-Control":"public, max-age=60","X-Content-Type-Options":"nosniff"})


def member(db,user,key,lock=False):
    row=db.execute(text("""SELECT c.*, a.title, a.visibility, a.status, a.end_at,
        CASE WHEN buyer=:me THEN seller ELSE buyer END AS peer
        FROM conversations c LEFT JOIN auctions a ON c.auction_id=a.id
        WHERE c.id=:key AND :me IN (buyer,seller)""" + (" FOR UPDATE OF c" if lock else "")),
        dict(me=user.id,key=key)).mappings().first()
    if not row:
        raise HTTPException(404,"Conversation unavailable")
    return row


def blocks(db,me,peer):
    return db.scalars(text("""SELECT owner_id FROM chat_blocks WHERE
        (owner_id=:me AND other_id=:peer) OR (owner_id=:peer AND other_id=:me)"""),dict(me=me,peer=peer)).all()


def private(response):
    response.headers["Cache-Control"]="private, no-store"


@router.get("/demo")
def demo_chat(db:DB):
    now=now_utc()
    item=db.scalar(select(Auction.id).join(User,User.id==Auction.seller_id).where(
        User.email=="studio@example.com",User.is_active.is_(True),Auction.visibility=="visible",
        Auction.status==AuctionStatus.ACTIVE,Auction.start_at<=now,Auction.end_at>now
    ).order_by(Auction.end_at.desc()).limit(1))
    return {"id":item}


@router.get("/existing/{lot}")
def existing(lot:uuid.UUID,user:Viewer,db:DB,response:Response):
    private(response)
    return {"id":db.scalar(text("SELECT id FROM conversations WHERE auction_id=:lot AND buyer=:me"),dict(lot=lot,me=user.id))}


@router.get("/inbox")
def inbox(user:Viewer,db:DB,response:Response,page:int=Query(default=0,ge=0,le=10000)):
    private(response)
    rows=db.execute(text("""SELECT c.id,c.auction_id,coalesce(a.title,'Seller chat') AS title,u.display_name AS peer,c.touched,
        c.seller=:me AS selling,u.email='studio@example.com' AS studio,
        (SELECT body FROM conversation_messages m WHERE m.conversation=c.id ORDER BY m.id DESC LIMIT 1) AS preview,
        (SELECT count(*) FROM conversation_messages m WHERE m.conversation=c.id AND m.author<>:me AND NOT m.seen) AS unread
        FROM conversations c LEFT JOIN auctions a ON a.id=c.auction_id
        JOIN users u ON u.id=CASE WHEN c.buyer=:me THEN c.seller ELSE c.buyer END
        WHERE :me IN (c.buyer,c.seller)
        ORDER BY c.touched DESC,c.id LIMIT 21 OFFSET :skip"""),dict(me=user.id,skip=page*20)).mappings().all()
    return {"items":[dict(x) for x in rows[:20]],"more":len(rows)>20}


@router.get("/messages/{key}")
def history(key:uuid.UUID,user:Viewer,db:DB,response:Response,before:int=Query(default=0,ge=0,le=2**63-1)):
    private(response)
    row=member(db,user,key)
    muted=blocks(db,user.id,row.peer)
    rows=db.execute(text("""SELECT id,body,sent,author=:me AS mine,seen
        FROM conversation_messages WHERE conversation=:key AND (:before=0 OR id<:before)
        ORDER BY id DESC LIMIT 51"""),dict(key=key,me=user.id,before=before)).mappings().all()
    peer=db.get(User,row.peer)
    return dict(items=[dict(x) for x in reversed(rows[:50])],more=len(rows)>50,studio=peer.email=="studio@example.com",
                title=row.title or "Seller profile",auction_id=row.auction_id,seller_id=row.seller,peer=peer.display_name,
                blocked=user.id in muted,can_send=not muted and peer.is_active and (not row.auction_id or (row.visibility=="visible" and row.status!="CANCELLED")))


class Note(BaseModel):
    auction_id: uuid.UUID | None = None
    seller_id: uuid.UUID | None = None
    conversation: uuid.UUID | None = None
    request_id: uuid.UUID
    body: str=Field(min_length=1,max_length=1000)


def studio_reply(lot, question):
    question=question.casefold()
    if any(word in question for word in ("ship","deliver","pay","pickup","collect","meet")):
        return "This listing is for practice. There’s no payment, delivery or pickup."
    if any(word in question for word in ("where","city","location","condition","new","used","defect")):
        return f"The listed condition is {lot.condition.replace('_',' ')}. The sample location is {lot.city}. I can’t inspect a physical item."
    if lot.status!=AuctionStatus.ACTIVE or lot.end_at<=now_utc():
        return "This auction has ended. You can check your result in My bids or browse other live items."
    if any(word in question for word in ("price","bid","cost","much","offer","minimum","available")):
        amount=next_bid_paise(lot)
        if amount is not None:
            return f"The current minimum is ₹{amount/100:,.2f}. Open the listing to check the latest price and place a practice bid. Chat messages never place bids."
    return "I’m the automatic Practice Studio assistant. Ask about the minimum bid, item condition or delivery. To talk to a person, choose a listing marked Chat with seller."


@router.post("/send")
def send(data:Note,user:Viewer,db:DB):
    body=clean(data.body)
    db.execute(select(User.id).where(User.id==user.id).with_for_update())
    if data.auction_id is None:
        studio=False
        if data.conversation:
            row=member(db,user,data.conversation,True)
            if row.auction_id or not db.get(User,row.peer).is_active:
                raise HTTPException(404,"Conversation unavailable")
        else:
            from crowd.storefront import seller_for
            if not data.seller_id:
                raise HTTPException(422,"Choose a seller")
            seller=seller_for(db,data.seller_id)
            if seller.id==user.id or seller.email=="studio@example.com":
                raise HTTPException(403,"Choose another member’s seller profile.")
            key=db.scalar(text("""INSERT INTO conversations(id,buyer,seller)
                VALUES (:id,:me,:seller) ON CONFLICT(buyer,seller) WHERE auction_id IS NULL
                DO UPDATE SET buyer=excluded.buyer RETURNING id"""),dict(id=uuid.uuid4(),me=user.id,seller=seller.id))
            row=member(db,user,key,True)
    else:
        lot=db.get(Auction,data.auction_id)
        if not lot or lot.visibility!="visible" or lot.status not in (AuctionStatus.ACTIVE,AuctionStatus.ENDED):
            raise HTTPException(404,"Listing unavailable")
        seller=db.get(User,lot.seller_id)
        studio=bool(seller and seller.email=="studio@example.com")
        if data.conversation:
            row=member(db,user,data.conversation,True)
            if row.auction_id!=lot.id:
                raise HTTPException(404,"Conversation unavailable")
        else:
            if not seller or (not studio and seller.demo_role!="seller") or not seller.is_active or seller.id==user.id:
                raise HTTPException(403,"Choose another member’s listing to start a chat.")
            if lot.status!=AuctionStatus.ACTIVE or lot.end_at<=now_utc():
                raise HTTPException(409,"This auction is closed to new conversations.")
            key=db.scalar(text("""INSERT INTO conversations(id,auction_id,buyer,seller)
                VALUES (:key,:lot,:me,:seller) ON CONFLICT(auction_id,buyer)
                DO UPDATE SET buyer=excluded.buyer RETURNING id"""),
                dict(key=uuid.uuid4(),lot=lot.id,me=user.id,seller=seller.id))
            row=member(db,user,key,True)
    if blocks(db,user.id,row.peer):
        raise HTTPException(403,"Messaging is disabled for this conversation.")
    args=dict(key=row.id,me=user.id,token=data.request_id,body=body)
    previous=db.scalar(text("""SELECT body FROM conversation_messages WHERE
        conversation=:key AND author=:me AND request_id=:token"""),args)
    if previous:
        if previous!=body:
            raise HTTPException(409,"Message already sent with different text")
        return {"id":row.id}
    if db.scalar(text("""SELECT count(*) FROM conversation_messages WHERE author=:me
         AND sent>now()-interval '1 minute'"""),args)>=15:
        raise HTTPException(429,"Please wait a minute before sending more messages.")
    db.execute(text("""INSERT INTO conversation_messages(conversation,author,request_id,body)
        VALUES (:key,:me,:token,:body)"""),args)
    if studio and user.id==row.buyer:
        db.execute(text("""INSERT INTO conversation_messages(conversation,author,request_id,body)
            VALUES (:key,:seller,:token,:body)"""),dict(key=row.id,seller=lot.seller_id,
              token=uuid.uuid4(),body=studio_reply(lot,body)))
    db.execute(text("UPDATE conversations SET touched=clock_timestamp() WHERE id=:key"),args)
    db.commit()
    return {"id":row.id}


class Control(BaseModel):
    key: uuid.UUID
    last:int=Field(default=0,ge=0,le=2**63-1)


@router.post("/read")
def seen(data:Control,user:Viewer,db:DB):
    member(db,user,data.key)
    db.execute(text("""UPDATE conversation_messages SET seen=true WHERE conversation=:key AND
        author<>:me AND id<=:last AND NOT seen"""),dict(key=data.key,last=data.last,me=user.id))
    db.commit()
    return {"ok":True}


@router.post("/block")
def block(data:Control,user:Viewer,db:DB,enabled:bool=True):
    row=member(db,user,data.key,True)
    db.execute(text("INSERT INTO chat_blocks VALUES(:me,:peer) ON CONFLICT DO NOTHING" if enabled else
                    "DELETE FROM chat_blocks WHERE owner_id=:me AND other_id=:peer"),dict(me=user.id,peer=row.peer))
    db.commit()
    return {"ok":True}


class Report(BaseModel):
    auction_id:uuid.UUID|None=None
    conversation:uuid.UUID|None=None
    reason:str=Field(min_length=3,max_length=240)


@router.post("/report")
def report(data:Report,user:Viewer,db:DB):
    if not data.auction_id:
        if not data.conversation or member(db,user,data.conversation).auction_id:
            raise HTTPException(404,"Conversation unavailable")
        db.execute(text("""INSERT INTO direct_chat_reports(reporter,conversation_id,reason)
            VALUES (:me,:thread,:reason) ON CONFLICT DO NOTHING"""),
            dict(me=user.id,thread=data.conversation,reason=clean(data.reason,3)))
        db.commit()
        return {"ok":True}
    lot=db.get(Auction,data.auction_id)
    if not lot or lot.visibility!="visible":
        raise HTTPException(404,"Listing unavailable")
    target=lot.seller_id
    if data.conversation:
        row=member(db,user,data.conversation)
        if row.auction_id!=lot.id:
            raise HTTPException(404,"Conversation unavailable")
        target=row.peer
    if target==user.id:
        raise HTTPException(403,"You cannot report yourself.")
    db.execute(text("""INSERT INTO community_reports(reporter,auction_id,target,reason)
        VALUES (:me,:lot,:target,:reason) ON CONFLICT DO NOTHING"""),
        dict(me=user.id,lot=lot.id,target=target,reason=clean(data.reason,3)))
    db.commit()
    return {"ok":True}
