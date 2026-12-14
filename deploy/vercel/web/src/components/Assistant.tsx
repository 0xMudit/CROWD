import { useEffect, useState, type FormEvent } from 'react'
import { ArrowUpRight, ArrowUp, RotateCcw } from 'lucide-react'
import { api, type Auction } from '../lib/api'
import { itemPath } from '../lib/item'
import { empty, interpret, rank, priceOf, rupees, type Intent } from '../lib/semantic'

export function useCatalog() {
  const [lots,set]=useState<Auction[]>([])
  const [phase,status]=useState('loading')
  const [tick,reload]=useState(0)
  useEffect(()=>{
    let open=true
    status('loading')
    api.auctions({page_size:100}).then(page=>{
      if(open){set(page.items); status('ready')}
    }).catch(()=>{if(open)status('error')})
    return ()=>{open=false}
  },[tick])
  return {lots,phase,retry:()=>reload(tick+1)}
}

export default function Assistant(){
  const {lots,phase,retry}=useCatalog()
  const [query,type]=useState('')
  const [turns,update]=useState<{q:string,intent:Intent}[]>([])
  const [now,time]=useState(Date.now)
  useEffect(()=>{
    const id=setInterval(()=>time(Date.now()),5000)
    return ()=>clearInterval(id)
  },[])
  const intent=turns.at(-1)?.intent??empty
  const matches=rank(lots,intent,now)
  function ask(raw:string){
    const q=raw.trim()
    if(!q)return
    update([...turns.slice(-5),{q,intent:interpret(q,lots,intent)}])
    time(Date.now())
    type('')
  }
  function submit(e:FormEvent){e.preventDefault();ask(query)}
  const summary=[intent.terms.join(' + '),intent.city,intent.max!==undefined? 'up to '+rupees(intent.max):'',intent.cheap?'lowest price first':''].filter(Boolean).join(' · ')
  const unclear=turns.length>0&&!summary
  return <>
    <div className="lab-tag">01 / Discovery</div>
    <h1>What are you looking for?</h1>
    <p>Ask in English, Hindi or Hinglish. Follow up with a city or budget. Your conversation stays on this page.</p>
    <div className="lab-box">
      {turns.length>0&&<div className="lab-turns">{turns.map((turn,i)=><span key={i}>{turn.q}</span>)}</div>}
      <form onSubmit={submit}>
        <input aria-label="Ask about an auction" value={query} onChange={e=>type(e.target.value)} placeholder={turns.length?'Try “under ₹5,000”':'Try “ghadi in Mumbai”'} maxLength={180}/>
        <button disabled={!query.trim()||phase!=='ready'} aria-label="Ask"><ArrowUp size={20}/></button>
      </form>
      <div className="lab-options">
        {(turns.length?['Under ₹5,000','Cheapest','Anywhere','Any price']:['Headphones under ₹3,000','मुंबई में घड़ी','Pune mein cycle']).map(q=>
          <button disabled={phase!=='ready'} key={q} onClick={()=>ask(q)}>{q}</button>)}
        {turns.length>0&&<button onClick={()=>{update([]);type('')}}><RotateCcw size={14}/> Reset</button>}
      </div>
    </div>
    {phase==='loading'?<p role="status">Loading public auctions…</p>:phase==='error'?<p role="alert">Catalog unavailable. <button onClick={retry}>Retry</button></p>:<>
      <div className="lab-line"><h2 role="status">{unclear?'Which item or price range?':summary?matches.length+(matches.length===1?' match · ':' matches · ')+summary:'Explore live auctions'}</h2>
        <button onClick={retry}>Refresh</button></div>
      {!unclear&&!matches.length&&<p>No matching live items in this sample. Try a broader budget or clear the city with “anywhere”.</p>}
      {!unclear&&<div className="lab-grid">{matches.slice(0,12).map(({a,matched,score})=>
        <a key={a.id} href={itemPath(a.id)}>
          {a.image_urls[0]&&<img src={a.image_urls[0]} alt="" loading="lazy"/>}
          <strong>{a.title} <ArrowUpRight size={15}/></strong><span>{rupees(priceOf(a))} · {a.city}</span>
          {matched.length>0&&<small>Matched {matched.join(', ')} · cosine {score.toFixed(3)}</small>}
        </a>)}</div>}
      <details><summary>How does the ranking work?</summary>
        <p>We fetched {lots.length} public listings, up to 100. The browser maps related words to shared concepts and learns their rarity from this sample. A title match weighs four times as much as a description match. A category match weighs twice as much.</p>
        <p>Cosine similarity compares the direction of the weighted vectors. A higher score means more overlap. This is a small vocabulary model and can miss unfamiliar phrasing. Prices are current or starting prices, before the next bid increment. Open the item to check its latest minimum.</p>
      </details>
    </>}
  </>
}
