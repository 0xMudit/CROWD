import {itemPath} from '../lib/item'
import {useEffect,useRef,useState} from 'react'
import {ArrowLeft,Flag,MessageCircle,Send,X} from 'lucide-react'
import {api,request,type User} from '../lib/api'
import {Dialog} from './ui/dialog'
import './community.css'

const base='/v1/community/'
const params=new URLSearchParams(location.search)
const demo=params.has("demo")
const lot=params.get('auction'),key=params.get('thread'),seller=params.get('seller')
const path=(id:string)=>'/messages?thread='+encodeURIComponent(id)
const err=(e:unknown)=>e instanceof Error?e.message:'Could not connect. Try again.'
const time=(date:string)=>new Date(date).toLocaleString('en-IN',{day:'numeric',month:'short',hour:'numeric',minute:'2-digit'})
const post=<T,>(action:string,data:object)=>request<T>(base+action,{method:'POST',body:JSON.stringify(data)})
type Conversation={studio:boolean;id:string;auction_id:string;peer:string;title:string;preview:string;unread:number;touched:string;selling:boolean}
type Note={id:number;body:string;sent:string;mine:boolean;seen:boolean}
type History={studio:boolean;items:Note[];title:string;peer:string;seller_id?:string;auction_id:string|null;more:boolean;can_send:boolean;blocked:boolean}

export function InboxLink(){
 return <a href="/messages" aria-current={location.pathname==='/messages'?'page':undefined}><MessageCircle/>Chat</a>
}
export function ChatLink({id,owner,studio}:{id:string;owner:boolean;studio?:boolean}){
 return <a className="chat-action" href={owner?'/messages':'/messages?auction='+id}><MessageCircle size={18}/>{owner?'Open inbox':studio?'Demo chat':'Chat with seller'}</a>
}
export function Report({lot,thread}:{lot:string|null;thread?:string}){
 const [open,show]=useState(false),[notice,set]=useState(''),[done,finish]=useState(false)
 if(done)return <span role="status">Report recorded</span>
 return <><button type="button" className="report-link" onClick={()=>show(true)}><Flag size={15}/>{thread?'Report':'Report listing'}</button>
 {open&&<Dialog className="auth-dialog demo-dialog report-dialog" title="Report an issue" onClose={()=>show(false)}>
 <button className="dialog-close" aria-label="Close report" onClick={()=>show(false)}><X/></button>
 <h2>Report an issue</h2><p>Choose the closest reason. Reports are stored for review. This practice service is not monitored in real time.</p>
 {['Spam or misleading information','Payment or contact request','Offensive content or harassment'].map(reason=><button key={reason} onClick={()=>void post('report',{auction_id:lot,conversation:thread,reason}).then(()=>finish(true)).catch(e=>set(err(e)))}>{reason}</button>)}
 <p role="alert">{notice}</p></Dialog>}</>
}

function Inbox(){
 const [page,turn]=useState(0),[result,load]=useState<{items:Conversation[];more:boolean}>(),[error,fail]=useState('')
 useEffect(()=>{
  let active=true,waiting=false
  async function refresh(){
    if(waiting||document.hidden)return
    waiting=true
    try{
     const data=await request<{items:Conversation[];more:boolean}>(base+'inbox?page='+page)
     if(active){load(data);fail('')}
    }catch(e){if(active)fail(err(e))}finally{waiting=false}
  }
  void refresh()
  const timer=setInterval(refresh,10000)
  return ()=>{active=false;clearInterval(timer)}
 },[page])
 return <><h1>Chats</h1><p>On a member’s listing, choose <strong>Chat with seller</strong> to send them a private message.</p>
 <a className="demo-start" href="/messages?demo=1"><MessageCircle size={17}/> Try demo chat · Automatic replies</a>
 {error&&<p role="alert">{error}</p>}
 {!result&&!error&&<p>Loading conversations…</p>}
 {result?.items.length===0&&<div className="inbox-empty"><MessageCircle/><h2>No conversations yet</h2><p>Browse auctions and start a conversation from a product card.</p><a href="/">Browse auctions →</a></div>}
 {result?.items.map(x=><a className="inbox-line" key={x.id} href={path(x.id)}>
 <div><small>{x.studio?'Automated demo':x.selling?'Selling':'Buying'} · {x.peer}</small><strong>{x.title}</strong><span>{x.preview}</span></div>
 <div><small>{time(x.touched)}</small>{x.unread>0&&<b>{x.unread} new</b>}</div></a>)}
 {page>0&&<button onClick={()=>turn(page-1)}>Previous</button>}
 {result?.more&&<button onClick={()=>turn(page+1)}>Next</button>}</>
}

function Thread({user}:{user:User}){
 const [data,set]=useState<History>(),[thread,pick]=useState(key),[body,type]=useState(''),[error,fail]=useState(''),[network,status]=useState('')
 const [sending,wait]=useState(false),[revision,bump]=useState(0),[older,keep]=useState<Note[]>([]),[more,allow]=useState(false)
 const token=useRef(''), box=useRef<HTMLDivElement>(null),latest=useRef(0)
 useEffect(()=>{
   if(thread)return
   let active=true
   if(seller&&!lot){
    void request<{id:string|null;peer:string}>(base+'direct/'+encodeURIComponent(seller)).then(r=>{
      if(!active)return
      if(r.id){location.replace(path(r.id));return}
      set({studio:false,items:[],auction_id:null,seller_id:seller,title:'Seller profile',peer:r.peer,more:false,blocked:false,can_send:true})
    }).catch(e=>{if(active)status(err(e))})
    return ()=>{active=false}
   }
   if(!lot)return
   void Promise.all([api.auction(lot),request<{id:string|null}>(base+'existing/'+encodeURIComponent(lot))]).then(([a,old])=>{
    if(!active)return
    if(old.id){location.replace(path(old.id));return}
    if(!a.chat_enabled||user.id===a.seller_id||a.status!=='active'){status('This listing is not open for new messages.');return}
    set({studio:!!a.studio_chat,auction_id:lot,items:[],more:false,title:a.title,peer:a.seller_display_name||'Seller',blocked:false,can_send:true})
   }).catch(e=>{if(active)status(err(e))})
   return ()=>{active=false}
 },[thread,user.id])
 useEffect(()=>{
  if(!thread)return
  let active=true,waiting=false
  async function refresh(){
   if(document.hidden||waiting)return
   waiting=true
   try{
    const info=await request<History>(base+'messages/'+encodeURIComponent(thread!))
    if(!active)return
    const last=info.items.at(-1)
    if(last&&last.id!==latest.current){
      if(latest.current===0)allow(info.more)
      const scroll=!box.current||box.current.scrollHeight-box.current.scrollTop-box.current.clientHeight<90||last.mine
      latest.current=last.id
      if(scroll)requestAnimationFrame(()=>{if(box.current)box.current.scrollTop=box.current.scrollHeight})
    }
    set(previous=>{
     if(!previous?.items.length)return info
     return {...info,items:[...previous.items.filter(x=>x.id<(info.items[0]?.id??0)),...info.items]}
    })
    status('')
    if(last&&info.items.some(x=>!x.mine&&!x.seen)&&!document.hidden)await post('read',{key:thread,last:last.id})
   }catch(e){if(active)status(err(e))}finally{waiting=false}
  }
  void refresh()
  const timer=setInterval(refresh,6000)
  return ()=>{active=false;clearInterval(timer)}
 },[thread,revision])
 async function loadOlder(){
  if(!thread||!data||sending)return
  wait(true)
  try{
   const first=older[0]??data.items[0]
   const info=await request<History>(base+'messages/'+encodeURIComponent(thread)+'?before='+first.id)
   keep([...info.items,...older]);allow(info.more)
  }catch(e){fail(err(e))}finally{wait(false)}
 }
 async function send(){
  if(!body.trim()||!data||sending)return
  wait(true);fail('')
  try{
   token.current ||= crypto.randomUUID()
   const result=await post<{id:string}>('send',{auction_id:data.auction_id,seller_id:data.seller_id,conversation:thread,request_id:token.current,body:body.trim()})
   token.current='';type('')
   if(!thread){history.replaceState(null,'',path(result.id));pick(result.id)}
   bump(n=>n+1)
  }catch(e){fail(err(e))}finally{wait(false)}
 }
 return <><a href="/messages"><ArrowLeft size={16}/> All messages</a>
 {network&&<p role="alert">{network}</p>}
 {!data&&!network&&<p>Opening chat…</p>}
 {data&&<>
 <div className="thread-header"><div><h2>{data.peer}</h2><a href={data.auction_id?itemPath(data.auction_id):'/seller/'+data.seller_id}>{data.title} ↗</a></div>
 {thread&&<div className="chat-settings"><Report lot={data.auction_id} thread={thread}/>
 <button disabled={sending} onClick={()=>{fail('');void post('block?enabled='+(!data.blocked),{key:thread}).then(()=>bump(n=>n+1)).catch(e=>fail(err(e)))}}>{data.blocked?'Unblock':'Block'}</button></div>}</div>
 <p className="chat-safe">{data.studio?'Demo chat · Automatic replies from Practice Studio. No human seller receives these messages.':'Practice only. Keep payments, links and personal details out of chat.'}</p>
 <div ref={box} className="chat-history" role="log" aria-label="Conversation">
 {more&&<button disabled={sending} onClick={()=>void loadOlder()}>Earlier messages</button>}
 {!data.items.length&&(data.studio?<div className="studio-prompts"><strong>Ask about this listing</strong>{['What is the minimum bid?','What condition is it in?','Is delivery available?'].map(text=><button key={text} onClick={()=>{token.current='';type(text)}}>{text}</button>)}</div>:<p>{data.auction_id?'Ask about the product’s condition or what’s included.':'Send a private message to '+data.peer+'.'}</p>)}
 {[...older,...data.items].map(m=><div key={m.id} className={m.mine?'mine':'theirs'}>{m.body}<small>{time(m.sent)}{m.mine?(m.seen?' · Read':' · Sent'):data.studio?' · Automated reply':''}</small></div>)}
 </div>
 {error&&<p role="alert">{error}</p>}
 {data.can_send?<form onSubmit={e=>{e.preventDefault();void send()}}>
 <input value={body} disabled={sending} onChange={e=>{type(e.target.value);token.current=''}} aria-label="Message" placeholder="Write a message…" maxLength={1000}/>
 <button disabled={!body.trim()||sending}><Send size={17}/>Send</button></form>:<p>{data.blocked?'You blocked this member.':'Messaging unavailable.'}</p>}</>}</>
}
function DemoStart(){
 const [error,fail]=useState('')
 useEffect(()=>{
  let active=true
  void request<{id:string|null}>(base+'demo',{authenticated:false}).then(r=>{
   if(!active)return
   if(r.id)location.replace('/messages?auction='+encodeURIComponent(r.id))
   else fail('No studio auctions are available right now.')
  }).catch(e=>{if(active)fail(err(e))})
  return ()=>{active=false}
 },[])
 return <><p>{error||'Opening a practice auction…'}</p><a href="/">Browse auctions</a></>
}
export function Messages({user,login}:{user:User|null;login:()=>void}){
 useEffect(()=>{document.title='Messages · CROWD'},[])
 return <main className="chat-panel">{!user?<><h1>{demo?'Demo chat':'Chat'}</h1><p>{demo?'Choose Buyer demo to try automatic replies from Practice Studio.':'Sign in to ask about an item or reply to buyers. You can also choose Buyer demo without a wallet.'}</p><button onClick={login}>Sign in to chat</button></>:user.demo_role==='admin'?<p>The admin demo cannot access member chats.</p>:demo?<DemoStart/>:lot||key||seller?<Thread user={user}/>:<Inbox/>}</main>
}
