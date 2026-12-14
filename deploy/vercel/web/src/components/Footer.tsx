import { ArrowUp, ArrowUpRight, BookOpen, ChevronRight, Globe2, Gavel, Store, ShieldCheck } from 'lucide-react'
import './footer.css'

const groups = [
  ['Explore', ['All auctions','/'], ['Ending this hour','/?ending=1h'], ['New arrivals','/?sort=newest'], ['Up to ₹2,000','/?max=2000&sort=price_asc']],
  ['Your CROWD', ['My account','/account'], ['Messages','/messages'], ['Saved searches','/account#searches'], ['Sell an item','/account#sell'], ['Seller guide','/docs#selling']],
  ['Help & safety', ['Help centre','/docs'], ['How bidding works','/docs#bidding'], ['Sign-in help','/docs#account'], ['Privacy & safety','/docs#safety']],
  ['Project', ['Engineering labs','/ml-lab'], ['Benchmarks','/benchmarks'], ['Architecture','/architecture'], ['ML features','/docs#learning'], ['Developer guide','/docs#developers'], ['GitHub','https://github.com/0xMudit/CROWD']]
] as const

export default function Footer({guide=false}:{guide?:boolean}){
  return <footer className="crowd-end" aria-label="CROWD links">
    {guide&&<div className="first-steps" id="how-it-works">
      <div><span><BookOpen size={16}/> New to CROWD?</span><h2>Try your first auction.</h2>
       <p>Try bidding in rupees. No money or goods change hands.</p></div>
      <div className="guide-actions"><a href="/docs#bidding"><Gavel/>Learn to bid<ChevronRight/></a>
       <a href="/docs#selling"><Store/>Start selling<ChevronRight/></a></div>
    </div>}
    <div className="end-grid">
      <div className="end-brand"><a className="wordmark" href="/"><img src="/favicon.svg" alt=""/>CROWD</a>
       <p>A practice auction marketplace for India.</p>
       <span><ShieldCheck size={16}/>Practice beta</span>
      </div>
      {groups.map(([heading,...links])=><nav key={heading} aria-label={'Footer '+heading}>
        <h3>{heading}</h3>{links.map(([name,url])=><a href={url} key={name}>{name}{url.startsWith('https')&&<ArrowUpRight size={14}/>}</a>)}
      </nav>)}
    </div>
    <div className="end-line"><span>© {new Date().getFullYear()} CROWD</span><span><Globe2 size={16}/> India · INR ₹</span>
     <button onClick={()=>{document.querySelector<HTMLElement>('header a,main a')?.focus({preventScroll:true});window.scrollTo(0,0)}}>Back to top <ArrowUp size={15}/></button></div>
  </footer>
}
