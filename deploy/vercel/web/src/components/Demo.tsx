import {useEffect,useState} from 'react'
import {ShoppingBag,Store,ChartNoAxesCombined,ArrowUpRight,KeyRound,Check} from 'lucide-react'
import {api,setAccessToken,type User,type Role} from '../lib/api'
import {Button} from './ui/button'
import {Dialog} from './ui/dialog'
import {Input} from './ui/input'
import {NativeSelect} from './ui/native-select'
import {SellerInsights,ReviewDesk} from './Intelligence'
import {PricePreview} from './Discovery'
import './demo.css'
import './seller-studio.css'
import {blankProduct, ProductEditor} from './ProductEditor'
import {signIn} from '../lib/wallet'

const roles=[
 ['buyer','Buyer','Find similar items, save favourites and bid.',ShoppingBag],
 ['seller','Seller','Forecast prices, publish lots and track demand.',Store],
 ['admin','Admin','Inspect bidding signals, experiments and model metrics.',ChartNoAxesCombined],
] as const
const message=(e:unknown)=>e instanceof Error?e.message:'Please retry.'
export function RoleDialog({onClose,onLogin}:{onClose:()=>void;onLogin:(u:User)=>void}){
 const [busy,wait]=useState(false),[error,fail]=useState(''),[key,change]=useState('')
 async function enter(role?:Role,network?:"Ethereum"|"Solana"){
  wait(true);fail('')
  try{
    const result=network?await signIn(network):role?await api.guest(role):await api.resume(key.trim())
    setAccessToken(result.access_token)
    onLogin(await api.me())
  }catch(e){fail(message(e))}finally{wait(false)}
 }
 return <Dialog title="Sign in to CROWD" className="auth-dialog demo-dialog" onClose={onClose}>
 <Button variant="ghost" className="dialog-close icon-button" aria-label="Close" onClick={onClose}>×</Button>
 <p className="eyebrow">CROWD / PRACTICE</p><h2>Welcome to CROWD</h2>
 <p>Sign in with your wallet. No payment required. Never share your recovery phrase.</p>
 <div className="wallet-row">{(['Ethereum','Solana'] as const).map(n=><Button disabled={busy} key={n} onClick={()=>void enter(undefined,n)}>{n==='Ethereum'?'MetaMask · Ethereum':'Phantom · Solana'}</Button>)}</div>
 {busy&&<p role="status">Waiting for sign-in…</p>}
 {error&&<p role="alert">{error}</p>}
 <h3>Try without a wallet</h3>
 <p>Explore for three hours without a wallet. Save a return key to come back.</p>
 {roles.map(([value,label,description,Icon])=><Button key={value} variant="ghost" className="role-pick" disabled={busy} onClick={()=>void enter(value)}>
 <Icon/><span>{label} demo<small>{description}</small></span><ArrowUpRight/></Button>)}
 <details><summary>Return to a buyer or seller account</summary><Input type="password" autoComplete="off" aria-label="Return key" placeholder="Your private return key" value={key} onChange={e=>change(e.target.value)}/><Button disabled={busy||!key.trim()} onClick={()=>void enter()}>Resume account</Button></details>
 </Dialog>
}


type Catalog=Awaited<ReturnType<typeof api.catalog>>['items']
type Listings=Awaited<ReturnType<typeof api.listings>>['items']
type StudioDialog = {action:'publish'} | {action:'price'|'cancel';listing:Listings[number]}
const rupees=(v:number)=>'₹'+v.toLocaleString('en-IN')
const validPrice=(v:string)=>/^\d{1,5}$/.test(v)&&Number(v)>=200&&Number(v)<=75000

function Studio({open}:{open:(id:string)=>void}){
 const [catalog,load]=useState<Catalog>([]),[lots,update]=useState<Listings>([])
 const [item,select]=useState(0),[price,setPrice]=useState('750'),[condition,setCondition]=useState('good'),[minutes,duration]=useState(15)
 const [busy,wait]=useState(false),[status,show]=useState('')
 const [page,setPage]=useState(0),[more,setMore]=useState(false)
 const [filter,search]=useState(''),[query,setQuery]=useState('')
 const [dialog,ask]=useState<StudioDialog|null>(null),[error,fail]=useState('')
 const [newPrice,setNewPrice]=useState('')
 const [catalogError,setCatalogError]=useState(''),[loading,setLoading]=useState(true)
 const [mode,modeSet]=useState<'custom'|'sample'|'relist'>('custom')
 const [form,change]=useState(blankProduct)
 const [preparing,prepare]=useState(false)
 const [source,restore]=useState<Listings[number]>()
 const lot=mode==='sample'?catalog[item]:mode==='relist'&&source?{...source,image:source.status==='cancelled'?'':source.image}:{...form,image:form.photos[0]}
 const valid=validPrice(price)
 const ready=!preparing&&valid&&(mode!=='custom'||(form.title.trim().length>=4&&form.description.trim().length>=10&&form.city.trim().length>=2&&form.photos.length>0))
 const visible=lots.filter(x=>(x.title+' '+x.status).toLowerCase().includes(filter.trim().toLowerCase()))
 const choices=catalog.map((x,i)=>({...x,i})).filter(x=>(x.title+' '+x.category).toLowerCase().includes(query.trim().toLowerCase()))

 async function refresh(index:number){
  setLoading(true)
  try{
   const result=await api.listings(index)
   update(result.items);setMore(result.more);setPage(index)
  }catch(e){show(message(e))}
  finally{setLoading(false)}
 }
 async function getCatalog(){
  setCatalogError('')
  try{
   const result=await api.catalog()
   if(!result.items.length)throw Error('The practice catalog is empty.')
   load(result.items)
   setPrice(String(result.items[0].price))
  }catch(e){setCatalogError(message(e))}
 }
 useEffect(()=>{void getCatalog();void refresh(0)},[])
 function review(next:StudioDialog){
  if(next.action==='price')setNewPrice(String(next.listing.start/100))
  fail('');ask(next)
 }
 async function confirmAction(){
  if(busy||!dialog)return
  wait(true);show('');fail('')
  try{
   if(dialog.action==='publish'){
    if(!lot||!ready)return
    const result=mode==='sample'?await api.publishDemo(item,condition,Number(price),minutes):
     await api.publishProduct({price:Number(price),minutes,condition,...(mode==='custom'?{product:{...form,photos:form.photos.map(x=>x.split(',')[1])}}:{relist:source?.id})})
    ask(null)
    show('Published. Your auction is live.')
    open(result.id)
    return
   }
   if(dialog.action==='price'&&!validPrice(newPrice))return
   await api.manage(dialog.listing.id,dialog.action,dialog.action==='price'?Number(newPrice):undefined)
   ask(null)
   show(dialog.action==='price'?'Price updated.':'Listing cancelled.')
  }catch(e){fail(message(e))}
  finally{
   if(dialog.action!=='publish')await refresh(page)
   wait(false)
  }
 }
 function relist(x:Listings[number]){
  if(x.image.startsWith('/v1/community/photos/')){
    restore(x);modeSet('relist');setCondition(x.condition);setPrice(String(x.start/100));duration(15)
    document.getElementById('create-lot')?.scrollIntoView({block:'start'})
    return
  }
  modeSet('sample')
  const index=catalog.findIndex(y=>y.image===x.image)
  if(index<0){show('This sample is no longer available. Choose another product.');return}
  select(index);setCondition(x.condition);setPrice(String(x.start/100));setQuery('');duration(15)
  document.getElementById('create-lot')?.scrollIntoView({block:'start'})
 }
 const dialogTitle=dialog?.action==='price'?'Edit starting price':dialog?.action==='cancel'?'Cancel auction?':'Review auction'
 return <section className="studio-panel seller-studio">
 <div className="listing-head"><h2>My listings</h2><Button variant="outline" disabled={busy||loading} onClick={()=>{show('');void refresh(page)}}>Refresh</Button><a href="#create-lot">+ New auction</a></div>
 <p>Change the price or cancel before the first bid. Ended and cancelled auctions can be listed again.</p>
 {loading&&!lots.length?<p>Loading listings…</p>:lots.length===0?<p>Your first auction will appear here.</p>:<>
 <Input type="search" placeholder="Filter this page by title or status" aria-label="Filter listings" value={filter} onChange={e=>search(e.target.value)}/>
 {visible.length===0&&<p>No matching listings on this page. <Button variant="ghost" onClick={()=>search('')}>Clear filter</Button></p>}
 {visible.map(x=><article className="lot-line" key={x.id}>
 {!(x.status==="cancelled"&&x.image.startsWith("/v1/"))&&<img src={x.image} alt=""/>}<div><strong>{x.title}</strong><small>{x.status} · {x.bid?'Top bid':'Start'} {rupees(x.price/100)} {x.order?' · '+x.order.replaceAll('_',' '):''}</small>
 {x.status==='active'&&<small>Ends {new Date(x.end_at).toLocaleString('en-IN')}</small>}</div>
 {x.status==='active'?<>
 {!x.bid&&<><Button variant="outline" disabled={busy||loading} onClick={()=>review({listing:x,action:'price'})}>Edit price</Button><Button variant="ghost" disabled={busy||loading} onClick={()=>review({listing:x,action:'cancel'})}>Cancel</Button></>}
 <Button onClick={()=>open(x.id)}>View ↗</Button></>:<Button disabled={!catalog.length||busy||preparing} onClick={()=>relist(x)}>Relist</Button>}
 </article>)}
 {(page>0||more)&&<div><Button disabled={loading||!page} onClick={()=>void refresh(page-1)}>Previous</Button> {page+1} <Button disabled={loading||!more} onClick={()=>void refresh(page+1)}>Next</Button></div>}</>}
 {status&&<p role="status">{status}</p>}

 <h2 id="create-lot">Create an auction</h2>
 <p>Publish up to three practice auctions per hour. No real sales or shipping.</p>
 <div className="compose-modes"><Button disabled={preparing} aria-pressed={mode==='custom'} onClick={()=>modeSet('custom')}>My product</Button><Button disabled={preparing} aria-pressed={mode==='sample'} onClick={()=>modeSet('sample')}>Use a sample</Button></div>
 {catalogError?<p role="alert">{catalogError} <Button variant="outline" onClick={()=>void getCatalog()}>Retry</Button></p>:!catalog.length||!lot?<p>Loading samples…</p>:<div className="studio-compose">
  <div>
   {mode==='custom'?<><h3><span>1</span> Product details</h3>
    <ProductEditor value={form} change={change} busy={preparing} setBusy={prepare} categories={Array.from(new Set(catalog.map(x=>x.category))).sort()}/></>:
    mode==='relist'?<><h3>Relist {source?.title}</h3><p>Reuse the original description and photos with new terms.</p></>:<>
   <h3><span>1</span> Choose a sample</h3>
   <Input type="search" aria-label="Search samples" placeholder="Search by product or category" value={query} onChange={e=>setQuery(e.target.value)}/>
   {choices.length?<div className="studio-catalog" role="group" aria-label="Sample products" key={query}>
    {choices.map(x=><Button key={x.image} variant="outline" aria-pressed={item===x.i} onClick={()=>{
     if(item!==x.i){select(x.i);setPrice(String(x.price))}
    }}>
     <img src={x.image} alt="" loading="lazy"/>
     <span>{x.title}</span>
     {item===x.i&&<Check aria-hidden="true"/>}
    </Button>)}
   </div>:<p>No samples found. <Button variant="ghost" onClick={()=>setQuery('')}>Clear search</Button></p>}
   </>}
   <h3><span>2</span> Set your terms</h3>
   <div className="studio-terms">
    <label>Condition<NativeSelect value={condition} onChange={e=>setCondition(e.target.value)}>{['new','like_new','good','fair','collectible'].map(x=><option key={x} value={x}>{x.charAt(0).toUpperCase()+x.slice(1).replace('_',' ')}</option>)}</NativeSelect></label>
    <label>Duration<NativeSelect value={minutes} onChange={e=>duration(+e.target.value)}>{[3,15,60].map(x=><option key={x} value={x}>{x} minutes</option>)}</NativeSelect></label>
    <label>Starting price (₹)<Input inputMode="numeric" aria-invalid={!valid} aria-describedby="price-range" value={price} onChange={e=>setPrice(e.target.value)}/></label>
   </div>
   <small id="price-range" className={valid?'':'invalid'}>Enter a whole number from ₹200 to ₹75,000.</small>
   <PricePreview key={[item,condition,price].join('-')} category={lot.category} condition={condition} start={valid?Number(price)*100:0}/>
  </div>
  <aside className="studio-preview">
   <h3>Listing preview</h3>
   {lot.image?<img src={lot.image} alt="Cover preview"/>:<div className="preview-empty">{mode==='relist'?'Original photos will be reused':'Your cover photo'}</div>}
   <strong>{lot.title||'Your product title'}</strong>
   {mode==='custom'&&<p>{form.city} · {form.category}<br/>{form.description}</p>}
   <p>{condition.replace('_',' ')} · {minutes} minutes</p>
   <b>{valid?rupees(Number(price)):'—'}</b>
   {!ready&&mode==='custom'&&<small>Add a title (4+ characters), city, description (10+ characters), a photo and a valid price.</small>}
   <Button disabled={!ready||busy} onClick={()=>review({action:'publish'})}>Review auction <ArrowUpRight/></Button>
  </aside>
 </div>}
 {dialog&&<Dialog title={dialogTitle} className="auth-dialog demo-dialog studio-confirm" onClose={()=>{if(!busy)ask(null)}}>
  <h2>{dialogTitle}</h2>
  <div className="studio-summary">
   {(dialog.action!=='publish'||lot.image)&&<img alt="" src={dialog.action==='publish'?lot.image:dialog.listing.image}/>}
   <div><strong>{dialog.action==='publish'?lot.title:dialog.listing.title}</strong>
   <p>{dialog.action==='publish'?rupees(Number(price))+' · '+condition.replace('_',' ')+' · '+minutes+' minutes':'Starts at '+rupees(dialog.listing.start/100)}</p></div>
  </div>
  {dialog.action==='publish'?<p>Publishing makes your listing and photos public. The first bid locks the price and prevents cancellation. No money or goods change hands.</p>:
   dialog.action==='cancel'?<p>This stops bidding immediately. You can relist the item later as a new auction.</p>:
   <label>New starting price (₹)<Input inputMode="numeric" autoFocus aria-invalid={!validPrice(newPrice)} aria-describedby="price-help" value={newPrice} onChange={e=>setNewPrice(e.target.value)}/>
    <small id="price-help" className={validPrice(newPrice)?'':'invalid'}>Enter a whole number from ₹200 to ₹75,000.</small></label>}
  {error&&<p role="alert">{error}</p>}
  <div className="studio-confirm-actions">
   <Button variant="ghost" disabled={busy} onClick={()=>ask(null)}>{dialog.action==='cancel'?'Keep auction':'Go back'}</Button>
   <Button variant={dialog.action==='cancel'?'destructive':'default'} disabled={busy||(dialog.action==='price'&&(!validPrice(newPrice)||Number(newPrice)===dialog.listing.start/100))} onClick={()=>void confirmAction()}>
    {busy?'Saving…':dialog.action==='publish'?'Publish practice auction':dialog.action==='price'?'Save price':'Cancel auction'}
   </Button>
  </div>
 </Dialog>}
 <SellerInsights/>
 </section>
}
export function DemoBar({user,changed,login,open}:{user:User|null;changed:(u:User)=>void;login:()=>void;open:(id:string)=>void}){
 const [busy,wait]=useState(false),[error,fail]=useState(''),[code,setCode]=useState('')
 const [dialog,ask]=useState<'upgrade'|'key'|null>(null)
 const role=user?.demo_role
 async function apply(){
   wait(true);fail('')
   try{
    if(dialog==='upgrade'){await api.upgrade();changed(await api.me());ask(null)}
    else setCode((await api.newKey()).code)
   }catch(e){fail(message(e))}finally{wait(false)}
 }
 return <div className="demo-zone">
 <div className="demo-bar" id="sell">
 <strong>{role==='buyer'?'Want to sell?':role==='seller'?'Seller tools':role==='admin'?'Admin tools':'Get started'}</strong>
 {!user&&<Button onClick={login}>Sign in or try a demo</Button>}
 {role==='buyer'&&<Button onClick={()=>ask('upgrade')}><Store/>Become a seller</Button>}
 {user&&<details><summary>Account settings</summary>
 {!user?.wallet_address&&role&&role!=='admin'&&<Button variant="ghost" onClick={()=>ask('key')}><KeyRound/>Return key</Button>}

 {user&&<Button variant="ghost" onClick={login}>Switch account</Button>}
 {user&&<Button variant="ghost" onClick={()=>{setAccessToken(null);location.assign('/')}}>Sign out</Button>}</details>}</div>
 {role==='seller'&&<Studio key={user?.id} open={open}/>}
 {role==='admin'&&<><h2>Admin demo · Read only</h2><ReviewDesk open={open}/></>}
 {dialog&&<Dialog title="Account settings" className="auth-dialog demo-dialog" onClose={()=>{if(!busy){ask(null);setCode('');fail('')}}}>
 <h2>{dialog==='upgrade'?'Become a seller':'Private return key'}</h2>
 <p>{dialog==='upgrade'?'Keep your bids, saved lots and preferences. You can still buy and bid. Seller tools only apply to practice auctions.':'Use this key in Sign in to resume your account on another device. Anyone with it has access. Generating a new key replaces the previous one.'}</p>
 {code?<Input readOnly aria-label="Private return key" value={code} onFocus={e=>e.target.select()}/>:<Button disabled={busy} onClick={()=>void apply()}>{dialog==='upgrade'?'Enable seller tools':'Generate private key'}</Button>}
 {error&&<p role="alert">{error}</p>}<Button variant="ghost" disabled={busy} onClick={()=>{ask(null);setCode('');fail('')}}>Close</Button>
 </Dialog>}
 </div>
}
