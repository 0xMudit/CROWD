"""Run from the source root via python -m tests.storefront in an isolated practice environment. All fixtures run in one rolled-back transaction."""
from api.index import app
from fastapi.testclient import TestClient
from crowd.practice import app as api
from crowd.database import engine,get_db
from sqlalchemy.orm import Session
from crowd.models import Order,OrderStatus,Auction,AuctionStatus,User,now_utc
from crowd.security import create_access_token
from datetime import timedelta
import uuid
with engine.connect() as conn:
 tx=conn.begin()
 try:
  def isolated():
   with Session(bind=conn,join_transaction_mode='create_savepoint',expire_on_commit=False) as session:yield session
  api.dependency_overrides[get_db]=isolated
  c=TestClient(api)
  db=Session(bind=conn,join_transaction_mode='create_savepoint',expire_on_commit=False)
  def guest(role):
   user=User(email=uuid.uuid4().hex+'@example.invalid',display_name='Test '+role,demo_role=role,password_hash='disabled',phone_verified_at=now_utc(),email_verified_at=now_utc())
   db.add(user);db.flush()
   return user,{'Authorization':'Bearer '+create_access_token(user)}
  seller,s=guest('seller');buyer,h=guest('buyer');other,o=guest('buyer')
  lot=Auction(seller_id=seller.id,title="Test photo",city="Pune",pincode="411001",description="Example",category="art",condition="good",starting_price_paise=30000,start_at=now_utc()-timedelta(days=1),end_at=now_utc()-timedelta(hours=1),status=AuctionStatus.ENDED)
  db.add(lot);db.flush()
  order=Order(auction_id=lot.id,buyer_id=buyer.id,seller_id=seller.id,total_paise=30000,status=OrderStatus.PAID,payment_deadline=now_utc()+timedelta(days=1))
  db.add(order);db.commit()
  id=str(seller.id);base='/v1/community/';profile='/v1/sellers/'+id
  print('profile',c.get(profile).status_code,flush=True)
  assert c.get(profile).json()['ended']==1
  assert c.get(base+'store/'+id+'?state=ended').json()['total']==1
  assert c.get('/v1/sellers/'+str(buyer.id)).status_code==404
  follow=base+'follow/'+id+'?enabled=true'
  assert c.put(follow,headers=s).status_code==409
  for _ in range(2): assert c.put(follow,headers=h).json()['followers']==1
  assert c.get(base+'following',headers=h).json()['items'][0]['id']==id
  assert c.put(base+'follow/'+id+'?enabled=false',headers=h).json()['followers']==0
  print('follow OK',flush=True)
  review='/v1/orders/'+str(order.id)+'/seller-review'
  data=dict(rating=4,review_text='Very helpful seller')
  assert c.post(review,headers=o,json=data).status_code==403
  assert c.post(review,headers=h,json=data).status_code==201
  assert c.post(review,headers=h,json=data).status_code==409
  assert c.get(profile).json()['average_rating']==4
  rid=c.get(profile).json()['reviews'][0]['id']
  assert c.post('/v1/seller-reviews/'+rid+'/reports',headers=o,json={'reason_code':'other','details':''}).status_code==201
  print('reviews OK',flush=True)
  note={'seller_id':id,'body':'Hello','request_id':str(uuid.uuid4())}
  chat=c.post(base+'send',headers=h,json=note).json()['id']
  assert c.get(base+'direct/'+id,headers=h).json()['id']==chat
  assert c.get(base+'messages/'+chat,headers=o).status_code==404
  assert c.post(base+'send',headers=s,json={**note,'conversation':chat,'body':'How can I help?'}).status_code==200
  assert len(c.get(base+'messages/'+chat,headers=h).json()['items'])==2
  assert c.get(base+'inbox',headers=s).json()['items'][0]['id']==chat
  print('chat OK',flush=True)
 finally:
  tx.rollback()
  api.dependency_overrides.clear()
  print('rolled back')
