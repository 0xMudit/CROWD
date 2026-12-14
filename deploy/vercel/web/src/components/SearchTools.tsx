import { useEffect, useState } from 'react'
import { Bookmark, BookmarkCheck, Search, Trash2, ArrowUpRight } from 'lucide-react'

const keys = ['q','category','city','condition','ending','min','max','sort'] as const
type Query = Record<typeof keys[number],string>
const store = 'crowd.searches.v1'
const limit = 12

// Store just the selected filters. Never save the rest of the URL or a destination.
function query(filters:Query) {
  const params = new URLSearchParams()
  for (const k of keys) {
    const value=filters[k]?.trim()
    if (value && !(k==='sort' && value==='ending')) params.set(k,value)
  }
  return params.toString()
}

function read():string[] {
  try {
    const data:unknown = JSON.parse(localStorage.getItem(store) || '[]')
    if (!Array.isArray(data)) return []
    return [...new Set(data.filter((s):s is string=>typeof s==='string' && !!s && s.length<=4000 &&
      Array.from(new URLSearchParams(s).keys()).every(k=>keys.some(field=>field===k))))].slice(0,limit)
  } catch { return [] }
}

function describe(value:string) {
  const p = new URLSearchParams(value)
  const sort = p.get('sort')
  return [p.get('q'), p.get('category'), p.get('city'), p.get('condition')?.replaceAll('_',' '),
    p.has('min') && 'From ₹'+p.get('min'), p.has('max') && 'Up to ₹'+p.get('max'),
    p.has('ending') && 'Ends in '+p.get('ending'),
    sort==='newest'?'Newest first':sort==='price_asc'?'Lowest price first':sort==='price_desc'?'Highest price first':''
  ].filter(Boolean).join(' · ')
}

function useLibrary(){
  const [saved,setSaved]=useState(read)
  const [message,notify]=useState('')
  useEffect(()=>{
    const sync=()=>setSaved(read())
    window.addEventListener('storage',sync)
    return ()=>window.removeEventListener('storage',sync)
  },[])
  function toggle(item:string){
    const current=read()
    const exists=current.includes(item)
    if(!exists && current.length>=limit){notify('Remove a saved search before adding another.');return}
    const next=exists?current.filter(s=>s!==item):[item,...current]
    try {
      localStorage.setItem(store,JSON.stringify(next))
      setSaved(next)
      notify(exists?'Search removed.':'Saved in this browser.')
    } catch { notify('Browser storage unavailable. Bookmark the page to keep this search.') }
  }
  return {saved,message,toggle}
}

export function SearchTools({filters}:{filters:Query}){
  const {saved,message,toggle}=useLibrary()
  const value=query(filters)
  const active=saved.includes(value)
  if(!value&&!saved.length)return null
  return <div className="query-tools">
    {value&&<button type="button" aria-pressed={active} onClick={()=>toggle(value)} title="Save the filters on this browser">
      {active?<BookmarkCheck size={16}/>:<Bookmark size={16}/>}{active?'Search saved':'Save search'}</button>}
    {saved.length>0&&<a href="/account#searches">Saved searches ({saved.length})</a>}
    {message&&<span role="status">{message}</span>}
  </div>
}

export function SearchLibrary(){
  const {saved,message,toggle}=useLibrary()
  useEffect(()=>{
    if(location.hash==='#searches') document.getElementById('searches')?.scrollIntoView()
  },[])
  return <section id="searches" className="query-library">
    <h2><Bookmark size={21}/>Saved searches</h2>
    <p>Save up to {limit} searches in this browser. Anyone using this browser profile can see them.</p>
    {saved.length===0?<a href="/?max=2000">Try a search up to ₹2,000 <ArrowUpRight size={16}/></a>:
    saved.map(value=><div key={value}><a href={'/?'+value}><Search size={16}/>{describe(value)}<ArrowUpRight size={16}/></a>
      <button aria-label={'Remove search '+describe(value)} onClick={()=>toggle(value)}><Trash2 size={17}/>Remove</button></div>)}
    {message&&<p role="status">{message}</p>}
  </section>
}
