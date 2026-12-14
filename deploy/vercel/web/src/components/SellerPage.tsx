import {useEffect,useState} from 'react'
import {CalendarDays,Check,ChevronRight,Clock3,Flag,MessageCircle,Plus,Search,Star,Store,Users} from 'lucide-react'
import {api, request,type SellerProfile,type User,type SellerReview} from '../lib/api'
import {itemPath} from '../lib/item'
import './storefront.css'

const base='/v1/community/'
const failure=(e:unknown)=>e instanceof Error?e.message:'Please try again.'
const date=(value:string)=>new Date(value).toLocaleDateString('en-IN',{month:'short',year:'numeric'})
type Profile=SellerProfile & {joined:string;studio:boolean;followers:number;active:number;ended:number;distribution:number[]}
type Lot={id:string;title:string;city:string;condition:string;image:string;end_at:string;price:number;has_bid:boolean}
type Subscription={following:boolean;followers:number}
type Tab='active'|'ended'|'reviews'

function Pages({page,total,size,setPage}:{page:number;total:number;size:number;setPage:(n:number)=>void}){
 const pages=Math.ceil(total/size)
 if(pages<2&&page===1)return null
 return <nav className="store-pages" aria-label="Pages">
  <button disabled={page===1} onClick={()=>setPage(page-1)}>← Previous</button>
  <span>{page} / {Math.max(page,pages)}</span>
  <button disabled={page>=pages} onClick={()=>setPage(page+1)}>Next →</button>
 </nav>
}

export function Following(){
 const [page,setPage]=useState(1)
 const [result,load]=useState<{items:{id:string;display_name:string}[];more:boolean}>()
 const [error,fail]=useState('')
 useEffect(()=>{
  let active=true
  const refresh=()=>{void request<NonNullable<typeof result>>(base+'following?page='+page).then(r=>{
   if(active){load(r);fail('')}
  }).catch(e=>{if(active)fail(failure(e))})}
  refresh()
  window.addEventListener('pageshow',refresh)
  return ()=>{active=false;window.removeEventListener('pageshow',refresh)}
 },[page])
 return <section className="follow-list" id="following">
  <h2><Users size={18}/> Sellers you follow</h2>
  {error?<p role="alert">{error}</p>:!result?<p>Loading…</p>:<>
   {!result.items.length&&<p>Open a seller profile from an auction and choose Follow to find them here.</p>}
   <div>{result.items.map(x=><a key={x.id} href={'/seller/'+x.id}><b>{x.display_name[0]}</b>{x.display_name}<ChevronRight size={16}/></a>)}</div>
   {page>1&&<button onClick={()=>setPage(page-1)}>Previous</button>}
   {result.more&&<button onClick={()=>setPage(page+1)}>Next</button>}
  </>}
 </section>
}

function Inventory({id,state}:{id:string;state:'active'|'ended'}){
 const [draft,type]=useState(''),[q,search]=useState(''),[page,turn]=useState(1)
 const [data,load]=useState<{items:Lot[];total:number}>(),[error,fail]=useState('')
 const [tick,retry]=useState(0)
 useEffect(()=>{
  const timer=setTimeout(()=>{search(draft.trim());turn(1)},300)
  return ()=>clearTimeout(timer)
 },[draft])
 useEffect(()=>{
  let active=true
  fail('');load(undefined)
  const params=new URLSearchParams({state,q,page:String(page)})
  void request<{items:Lot[];total:number}>(base+'store/'+encodeURIComponent(id)+'?'+params,{authenticated:false}).then(r=>{
    if(active)load(r)
  }).catch(e=>{if(active)fail(failure(e))})
  return ()=>{active=false}
 },[page,state,q,id,tick])
 return <section aria-label="Seller listings">
 <div className="inventory-search"><h2>{state==='active'?'Live auctions':'Past auctions'}</h2>
 <label><Search size={18}/><input type="search" value={draft} maxLength={100} onChange={e=>type(e.target.value)} placeholder="Search this seller" aria-label="Search this seller"/></label></div>
 {error?<p role="alert">{error} <button onClick={()=>retry(tick+1)}>Try again</button></p>:!data?<p role="status">Loading listings…</p>:<>
 {!data.items.length&&<div className="no-lots"><Store/><h3>{q?'No matching listings':state==='active'?'No live auctions right now':'No past auctions yet'}</h3>
 {q?<button onClick={()=>type('')}>Clear search</button>:page===1&&<a href="/">Browse all auctions →</a>}</div>}
 <div className="store-lots">{data.items.map(x=><a href={itemPath(x.id)} key={x.id}>
 <div>{x.image?<img src={x.image} loading="lazy" alt=""/>:<Store/>}
 <span><Clock3 size={14}/>{state==='ended'?'Ended':'Ends '+new Date(x.end_at).toLocaleString('en-IN',{day:'numeric',month:'short',hour:'numeric',minute:'2-digit'})}</span></div>
 <h3>{x.title}</h3><p>{x.condition.replaceAll('_',' ')} · {x.city}</p>
 <footer><b>₹{(x.price/100).toLocaleString('en-IN')}</b>{x.has_bid?state==='active'?'Current bid':'Top bid':'Starting price'}</footer>
 </a>)}</div>
 <Pages page={page} size={12} total={data.total} setPage={n=>{turn(n);document.getElementById('store-tabs')?.scrollIntoView()}}/>
 </>}
 </section>
}

function Review({review,user,login}:{review:SellerReview;user:User|null;login:()=>void}){
 const [message,set]=useState(''),[busy,wait]=useState(false)
 async function report(){
  if(!user){login();return}
  if(!window.confirm('Report this review for moderation?'))return
  wait(true)
  try{const r=await api.reportSellerReview(review.id,'other','');set(r.review_hidden_for_moderation?'Hidden for review.':'Report submitted.')}
  catch(e){set(failure(e))}finally{wait(false)}
 }
 return <article className="buyer-review">
 <strong>{review.reviewer_label}</strong> · {date(review.created_at)}
 <div aria-label={review.rating+' out of 5 stars'}>{[1,2,3,4,5].map(n=><Star key={n} size={16} fill={n<=review.rating?'currentColor':'none'}/>)}</div>
 {review.review_text&&<p>{review.review_text}</p>}
 <a href={itemPath(review.auction_id!)}>{review.auction_title} ↗</a>
 {message?<p role="status">{message}</p>:user?.demo_role!=='admin'&&<button disabled={busy} onClick={()=>void report()}><Flag size={13}/> Report</button>}
 </article>
}

function Ratings({profile,user,login,page,turn}:{profile:Profile;user:User|null;login:()=>void;page:number;turn:(n:number)=>void}){
 return <section className="store-reviews">
  <aside><h2>{profile.average_rating?.toFixed(1)??'No ratings yet'}</h2>
   <p>{profile.rating_count} {profile.rating_count===1?'rating':'ratings'} from practice purchases</p>
   {profile.distribution.map((n,i)=><div key={i}>{5-i}<Star size={14} fill="currentColor"/><meter min={0} max={profile.rating_count||1} value={n} aria-label={(5-i)+' star ratings'}/>{n}</div>)}
  </aside>
  <div><h2>Buyer reviews</h2><p>After practice checkout, buyers can leave one review per order in <a href="/account">Account → Orders</a>.</p>
   {profile.reviews.map(r=><Review key={r.id} review={r} user={user} login={login}/>)}
   <Pages page={page} total={profile.rating_count} size={10} setPage={turn}/>
  </div>
 </section>
}

export function SellerPage({id,user,login}:{id:string;user:User|null;login:()=>void}){
 const [tab,select]=useState<Tab>(location.hash==='#reviews'?'reviews':location.hash==='#ended'?'ended':'active')
 const [page,turn]=useState(1),[profile,load]=useState<Profile>(),[following,follow]=useState(false)
 const [busy,wait]=useState(false),[ready,mark]=useState(false),[error,fail]=useState(''),[notice,show]=useState('')
 const owner=user?.id===id,admin=user?.demo_role==='admin'
 const endpoint=base+'follow/'+encodeURIComponent(id)
 useEffect(()=>{
  let active=true
  fail('')
  void request<Profile>('/v1/sellers/'+encodeURIComponent(id)+'?review_page='+page,{authenticated:false}).then(r=>{
    if(active){load(r);document.title=r.display_name+' · Seller on CROWD'}
  }).catch(e=>{if(active)fail(failure(e))})
  return ()=>{active=false}
 },[id,page,user?.id])
 useEffect(()=>{
  let active=true
  mark(false);follow(false);show('')
  if(user&&!owner&&!admin)void request<Subscription>(endpoint).then(r=>{
    if(active){follow(r.following);mark(true)}
  }).catch(e=>{if(active)show(failure(e))})
  return ()=>{active=false}
 },[user?.id,owner,admin,endpoint])
 async function toggle(){
  if(!user){login();return}
  wait(true);show('')
  try{
    const r=await request<Subscription>(endpoint+'?enabled='+!following,{method:'PUT'})
    load(old=>old&&{...old,followers:r.followers});follow(r.following)
    show(r.following?'Following · Find this seller in Account.':'Unfollowed.')
  }catch(e){show(failure(e))}finally{wait(false)}
 }
 if(error)return <main className="store-page"><h1>Seller unavailable</h1><p role="alert">{error}</p><a href="/">Browse auctions →</a></main>
 if(!profile)return <main className="store-page"><p role="status">Loading seller…</p></main>
 const p=profile
 return <main className="store-page">
 <nav className="item-crumbs" aria-label="Breadcrumb"><a href="/">Marketplace</a> / <span>Seller profile</span></nav>
 <section className="store-banner">
  <div className="store-avatar">{p.display_name.slice(0,1).toUpperCase()}</div>
  <div className="store-title"><small>{p.studio?'Practice Studio · Automated':'Marketplace seller'}</small><h1>{p.display_name}</h1>
   <span><CalendarDays size={15}/> Joined {date(p.joined)}{p.city?' · '+p.city:''}</span></div>
  <div className="store-buttons">
   {owner?<a href="/account#sell">Manage listings</a>:admin?<span>Read-only admin demo</span>:<>
    <button aria-pressed={following} title={following?'Unfollow seller':'Follow seller'} disabled={busy||Boolean(user&&!ready)} onClick={()=>void toggle()}>{following?<Check/>:<Plus/>}{following?'Following':'Follow'}</button>
    <a href={p.studio?'/messages?demo=1':'/messages?seller='+id}><MessageCircle/>{p.studio?'Demo chat':'Chat with seller'}</a></>}
  </div>
  {notice&&<p role="status">{notice}</p>}
  <div className="store-stats">
    <button onClick={()=>{select('reviews');location.hash='reviews'}}><b><Star size={18} fill="currentColor"/>{p.average_rating?.toFixed(1)??'—'}</b>{p.rating_count===1?'1 rating':p.rating_count+' ratings'}</button>
    <div><b>{p.followers}</b>{p.followers===1?'Follower':'Followers'}</div>
    <div><b>{p.active}</b>Live listings</div>
    <div><b>{p.completed_sales_count}</b>Practice sales</div>
  </div>
 </section>
 <nav id="store-tabs" aria-label="Seller sections">{([['active','Listings',p.active],['ended','Ended',p.ended],['reviews','Reviews',p.rating_count]] as const).map(([value,text,count])=>
   <button key={value} aria-pressed={tab===value} onClick={()=>{select(value);history.replaceState(null,'','#'+value)}}>{text} <span>{count}</span></button>)}</nav>
 {tab==='reviews'?<Ratings profile={p} user={user} login={login} page={page} turn={n=>{turn(n);document.getElementById('store-tabs')?.scrollIntoView()}}/>:<Inventory key={tab} state={tab} id={id}/>}
 </main>
}
