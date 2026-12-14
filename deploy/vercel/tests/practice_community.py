"""Smoke test a disposable practice environment. Creates accounts and test content."""
import os
import httpx
c=httpx.Client(base_url=os.environ["CROWD_TEST_ORIGIN"],timeout=25)
import uuid,base64
from pathlib import Path
def guest(role):
 r=c.post('/v1/practice/guest?role='+role)
 assert r.status_code==200,r.status_code
 return {'Authorization':'Bearer '+r.json()['access_token']}
s,u,o=guest('seller'),guest('buyer'),guest('buyer')
L='/v1/practice/listings'
P='/v1/community/'
prod={'category':'music','city':'Pune','title':'Acoustic guitar preview','description':'CROWD test auction with a studio guitar','photos':[base64.b64encode(Path('web/public/practice/guitar.jpg').read_bytes()).decode()]}
details={'price':3500,'condition':'good','minutes':3,'product':prod}
assert c.post(L,headers=u,json=details).status_code==403
assert c.post(L,headers=s,json={**details,'product':{**prod,'photos':['aW52YWxpZA==']}}).status_code==422
r=c.post(L,headers=s,json=details)
print('custom listing',r.status_code)
assert r.status_code==200,str(r.json())[:160]
aid=r.json()['id']
try:
 a=c.get('/v1/auctions/'+aid).json()
 assert a['chat_enabled']
 path=a['image_urls'][0]
 photo=c.get(path)
 print('photo',photo.status_code,photo.headers.get('content-type'),len(photo.content))
 assert photo.status_code==200
 note=dict(auction_id=aid,request_id=str(uuid.uuid4()),body='Is a case included?')
 assert c.post(P+'send',json=note,headers=s).status_code==403
 chat=c.post(P+'send',json=note,headers=u).json()['id']
 assert c.post(P+'send',json=note,headers=u).json()['id']==chat
 print('inbox',c.get(P+'inbox',headers=s).json()['items'][0]['unread'])
 assert c.get(P+'messages/'+chat,headers=o).status_code==404
 assert c.post(P+'send',headers=o,json={**note,'conversation':chat}).status_code==404
 assert c.post(P+'read',headers=s,json={'key':chat,'last':999999}).status_code==200
 assert c.post(P+'send',headers=s,json={**note,'conversation':chat,'body':'Yes, with the case.'}).status_code==200
 assert len(c.get(P+'messages/'+chat,headers=u).json()['items'])==2
 assert c.post(P+'block',headers=u,json={'key':chat}).status_code==200
 assert c.post(P+'send',headers=s,json={**note,'conversation':chat,'request_id':str(uuid.uuid4())}).status_code==403
 print('privacy, retry, read, reply, block passed')
finally:
 print('cancel test listing',c.post(L+'/'+aid,headers=s,json={'action':'cancel'}).status_code)
