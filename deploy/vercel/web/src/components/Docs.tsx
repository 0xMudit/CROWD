import { ScaleLab } from './ScaleLab'
import Evidence, { Diagram } from './Evidence'
import { PictureStory, TopicPicture } from './PictureGuide'
import BidExample from './BidExample'
import research from '../engineering.json'
import { ScreenTour } from './Portfolio'
import {useState,useEffect} from 'react'
import {ChartColumn,Users,MessageCircle, ArrowRight, BookOpen, Gavel, Store, Search, Layers, UserRound, ShieldCheck, Sparkles, Package, CircleHelp} from 'lucide-react'
import Footer from './Footer'
import './docs.css'

const topics=[
 ['start','Project tour',BookOpen,'Follow Asha and Dev in a five-part photo story about bidding for headphones, a lost connection and a safe retry.','Browse auctions','/',[
  ['Which role should I try first?','Open Sign in. Choose Buyer demo to try bidding, Seller demo to list an item, or Admin demo for a read-only view of activity and model results. You can browse without signing in.'],
  ['How can I try both sides of an auction?','Open separate browser profiles for a seller and a buyer. Publish a sample listing as the seller. Copy its link and open it as the buyer. Place a practice bid and check the seller’s listings.'],
  ['What is simulated?','Bids change the shared leaderboard and create practice orders. Member listings and photos are public, but all sales are simulated. No money, tokens or goods change hands.']
 ]],
 ['scale','Scaling to 1M',ChartColumn,'A million people can browse different products. What happens when they all want the same pair of headphones? Change the traffic mix and follow each request.','Explore architecture','/architecture#scale',[
   ['Is concurrency the same as requests per second?', 'Concurrency counts work in progress. Throughput counts completions per second. In a stable system, Little’s law relates average concurrency to throughput times mean time in the system. Holding one million requests in flight at a mean of two seconds would require 500,000 completions per second. That is a sizing example, not a forecast.'],
   ['What would the read path look like?', 'Serve images from a CDN. Give only public catalog responses short cache lifetimes, keyed by query, sort, filters and page. Collapse identical refreshes into one request. Feed a search index from committed changes and measure indexing delay. A stale listing must never authorize a bid.'],
   ['Where do writes go?', 'After authentication and admission checks, route by auction ID to one authoritative writer. Keep the auction, bid history and retry records on a consistent transaction boundary. Preserve the buyer’s idempotency key scope across partitions. Use a fencing token during failover so an old owner cannot accept writes after ownership changes.'],
   ['What if every buyer wants the same listing?', 'Sharding helps separate auctions. A single price still needs a serial decision. If a lock were held for 10 ms per decision, even an ideal single lane could handle only 100 decisions a second. Measure actual lock time. Limit waiting, report overload clearly and let buyers choose whether to retry.'],
   ['What happens to the database during a surge?', 'Bound API concurrency and database sessions per partition. Reserve a share for bids and settlement. Shed optional ranking work when queues fill. Reject excess requests before they take a connection, with a retry delay. Track pool wait, row lock time, conflict rate, retry volume and tail latency separately.'],
   ['How do we know an order is safe?', 'CROWD creates practice orders. A paid launch would require verified payment callbacks, a durable ledger, reconciliation and refund tests. Test duplicate and delayed events as well as out-of-order delivery. Never infer payment from a browser redirect.'],
   ['How would we prove the target?', 'Use an isolated production-sized environment with distributed load generators. Increase traffic in stages, record actual in-flight requests at the edge and origin, then hold the peak. Separate reads from writes, repeat with a cold cache, concentrate bids on one listing and fail over a writer. Include rejected requests and client timeouts.'],
   ['What would count as a pass?', 'Set a latency budget and an error budget per operation before the test. Publish offered and completed rates, queue depths, p50, p95 and p99, rejection counts and recovery time. Verify monotonic accepted prices, one receipt per retry key and at most one order per lot. Reject any run that loses an acknowledged bid, even if its latency looks good.']
 ]],
 ['engineering','Engineering Q&A',Layers,'Follow two competing bids from the first tap through settlement. Explore what the research suggests and what the code actually does.','See the architecture','/architecture',research.map(r=>[r.q,r.a,r.lesson,r.trade] as const)],
 ['results','Test results',ChartColumn,'See which checks passed, how long buyers waited and what three local load tests tell us about competing bids.','Explore the architecture','/architecture',[
   ['How do we know the right buyer leads?', 'The runner checks that prices rise with every accepted bid, that the recorded price matches the highest bid and that the leader placed that bid. The same checks run for every auction.'],
   ['Why count retries separately?', 'A bid can be too low by the time it reaches the server. The test runner resubmits the new minimum until it succeeds or reaches its limit. In the app, the buyer decides whether to raise the offer.'],
   ['What still needs testing?', 'Measure API time, lock waits and queueing separately on an idle host. Repeat with the same number of buyers and change one variable at a time. Native device checks and production capacity require separate tests.']
 ]],
 ['account','Accounts & wallets',UserRound,'Return to your bids, listings, messages and orders.','Open my account','/account',[
  ['Can I sign in without an email?','Choose Sign in, then MetaMask for Ethereum or Phantom for Solana. Approve the account connection and sign the CROWD message within five minutes. The first signature creates a buyer account. Use the same address to return.'],
  ['How can I return to my demo account?','Buyer and seller demos last three hours. Before switching, open Account → Account settings → Return key and generate a private return code for this demo only. Use the return option in Sign in to resume. A new return key replaces the old one.'],
  ['How do I switch accounts or sign out?','Open Account settings to switch accounts or sign out of this tab. Wallet and demo accounts are separate. Switching accounts does not transfer listings.']
 ]],
 ['search','Search & save',Search,'Find the right items and come back to them.','Browse up to ₹2,000','/?max=2000',[
  ['How do I narrow the results?','Search by title or pick a category. Open Filters for city, condition, end time and prices in rupees. Select Done. Sort by price, newest or ending soonest. Clear all restores the full list.'],
  ['How do I save a search?','Choose Save search on a filtered page. Find it again under Account → Saved searches. The search opens fresh results and keeps the sort order. Up to 12 searches are stored in this browser profile, even after sign-out. Remove them on shared devices.'],
  ['Can I save or share a listing?','Tap the heart to add an auction to Saved. In View & bid, use Copy link or the device share menu when available. The link opens that auction directly.'],
  ['Can I search with a photo?','Sign in as a buyer or seller and open Filters → Find by photo. Choose a still JPEG, PNG or WebP up to 2 MB. The service compares colours and shapes in memory. It cannot verify authenticity.']
 ]],
 ['bidding','Bidding rules',Gavel,'Check the current price, time left and minimum before bidding.','Find an auction','/?ending=1h',[
  ['How do I place my first bid?','Select View & bid. Check the seller profile and condition. Sign in, choose Use minimum or enter a higher amount in rupees, then press Place bid. You cannot bid on your own item.'],
  ['How much do I bid?','The first bid may equal the starting price. After that the minimum rises with the current bid. The calculator below shows the next minimum for an example. Always check the live price before submitting.'],
  ['What if another bidder is faster?','The server rechecks the minimum after locking the auction. If your amount is too low, check the new minimum. An accepted bid in the final two minutes adds two minutes, up to three extensions.'],
  ['How do I know if I won?','Open My bids to check your position. The highest eligible bidder wins when time runs out and the reserve, if any, is met. An unmet reserve means no sale.']
 ]],
 ['profiles','Seller profiles',Users,'Check a seller’s auctions and reputation before bidding.','Browse auctions','/',[
  ['Where can I see a seller’s other listings?','Open an item, then select the seller’s name. Browse Listings and Ended, or search by product title. Drafts, cancelled and hidden items stay off the storefront.'],
  ['How can I follow or contact a seller?','Sign in as a buyer, choose Follow and find the seller again under Account → Sellers you follow. Choose Following to unfollow. Chat with seller opens a private conversation independent of an item. Practice Studio uses automatic demo replies.'],
  ['Who can leave a review?','Complete a simulated purchase and go to Account → Orders. Rate your seller once per order and optionally leave a public comment. Do not share contact information. The average includes only published reviews from completed practice orders.']
 ]],
 ['messages','Messages',MessageCircle,'Ask about an auction without sharing personal contact details.','Open messages','/messages',[
  ['Where do I start a conversation?','Open a member’s product page from the photo, title or View & bid. Choose Chat with seller below the seller’s name. Sign in and send your question. Each buyer has a separate conversation for that auction. For general questions, choose Chat with seller on a member’s profile. Practice Studio listings have Demo chat instead. They give automated answers about the minimum bid, condition and delivery.'],
  ['How do I find a reply?','Open Chat to see new replies. The inbox refreshes every ten seconds and an open conversation checks for replies every six seconds. Keep a return key for a demo account before signing out.'],
  ['What should I keep out of chat?','Messages are stored on the service. Do not share addresses, contact information, payment details or secrets. Block stops messages between both accounts. Report records a concern for review. The beta has no live moderation team.']
 ]],
 ['orders','Wins & checkout',Package,'Follow a winning bid through the practice checkout.','Go to account','/account',[
  ['Where are my winning bids?','Open Account → Orders after bidding closes. If a just-ended auction is missing, reopen Orders to refresh settlement. A pending order has a 48-hour checkout window.'],
  ['What happens at practice checkout?','Open checkout, review the rupee breakdown and select Simulate payment. No card, address, wallet transaction or delivery is required.']
 ]],
 ['selling','Selling & listings',Store,'Publish your first practice auction and manage it.','Start selling','/account#sell',[
  ['Can a buyer become a seller?','Choose Sell and sign in. Buyers can choose Become a seller → Enable seller tools. You keep your existing bids and can still buy.'],
  ['How do I upload my own product?','Open New auction → My product. Add the title, category, city and description. Choose one to three JPEG, PNG or WebP photos up to 8 MB each. Set the cover. Photos are compressed and become public when you publish. Only share content you own.'],
  ['What prices and durations can I choose?','Alternatively, choose Use a sample to try a catalog item. Set the condition, a starting price of ₹200 to ₹75,000 in whole rupees and a duration of 3, 15 or 60 minutes.'],
  ['How do I publish an auction?','Check the preview, select Review auction and confirm with Publish practice auction. Each seller can publish three listings per hour. Other practice users can now bid.'],
  ['Can I edit, cancel or relist an item?','In My listings, use Edit price or Cancel before the first bid. Once bidding starts the terms are locked. Relist copies an ended or cancelled item for you to review as a new auction.']
 ]],
 ['learning','Search & ML',Sparkles,'Use optional recommendations and understand model limits.','See model architecture','/architecture',[
  ['How does smart search understand a query?','Try ghadi under ₹5000 with Smart search. A small dictionary maps terms across Hindi, Hinglish and English. Photo matches and similar auctions are suggestions.'],
  ['How do I control my recommendations?','Below the catalog, expand Personalised recommendations. Personalize picks learns from views, saves and bids in this tab. Turn off & clear resets it. Enable account picks separately to use recent activity on other devices. Turn off & delete history removes the stored recommendation signals.'],
  ['What does the closing estimate mean?','Estimate closing price uses a regression trained on synthetic sales. Its estimate can be wrong. Only accepted bids determine the result.'],
  ['What can an admin see?','The read-only Admin demo shows aggregate experiments, model accuracy and unusual bidding patterns. Review signals do not automatically punish bidders.']
 ]],
 ['safety','Privacy & safety',ShieldCheck,'Keep demo access and wallet sign-in separate.','Manage my account','/account',[
  ['What should I check before signing?','Check the site address and read the sign-in message. CROWD never asks for a seed phrase, a wallet private key, an approval to spend tokens or a transfer. Cancel an unexpected prompt.'],
  ['Which data stays on my device?','The service stores wallet account identifiers, listings, photos, messages, auction activity and orders. Cancelling a listing does not delete its stored photos. This tab holds your sign-in session. Saved searches are local to the browser. Never enter private data into search fields.'],
  ['Who can use a return key?','Anyone holding your CROWD return key can reopen your demo account. Replace it from Account settings if it was shared. It is unrelated to your crypto wallet.']
 ]],
 ['developers','Developer guide',Layers,'Trace a request from the interface to storage.','Explore architecture','/architecture',[
  ['What runs in the browser and on the server?','React and TypeScript render the marketplace, account and help pages. Vite builds static assets. Vercel serves these and routes API requests to FastAPI.'],
  ['Can I inspect a real API response?','GET /v1/auctions returns paginated results. Try the example below. Filter prices use whole rupees. API fields ending in _paise use hundredths of a rupee.'],
  ['What prevents a duplicate bid?','An authenticated bid has a unique retry key. A PostgreSQL transaction locks the auction row, checks eligibility and the current minimum, then updates the leader. A retry with the same key avoids a duplicate bid.'],
  ['How does the hosted demo differ from the local stack?','Supabase hosts the practice PostgreSQL schema. The API restricts available routes and checks ownership. Catalog and order requests help settle ended lots. The public practice deployment does not process real payments.']
 ]],
 ['faq','Troubleshooting',CircleHelp,'Quick answers to common questions.','Visit the marketplace','/',[
  ['Why is my wallet missing?','Use a browser with a compatible extension or open the site in the wallet’s browser. If the message expires, start sign-in again. You can also choose a demo.'],
  ['Why did my search return nothing?','Clear all filters or broaden the price and time range. Only currently available auctions appear. A saved search can have different results each visit.'],
  ['Why is editing disabled?','Confirm you are the owner and the auction is active without bids. Refresh My listings. If the auction ended, choose Relist.'],
  ['Why does my account look empty?','Starting a new demo creates a different account. Resume with your saved return key or use the same wallet address as before.']
 ]]
] as const

function Calculator(){
 const [amount,set]=useState('3200')
 const n=Number(amount),step=n<10000?100:n<100000?500:n<1000000?1000:5000
 return <section className="example"><h3>Try a bid amount</h3><p>This example never submits a bid.</p>
 <label>Current bid in whole rupees<input type="number" min="1" value={amount} onChange={e=>set(e.target.value)}/></label>
 <output aria-live="polite">{!Number.isSafeInteger(n)||n<1?'Enter a positive whole amount':n+step>20000000?'Above the bid limit':'Next minimum ₹'+(n+step).toLocaleString('en-IN')+'  (+₹'+step.toLocaleString('en-IN')+')'}</output></section>
}

function ResearchAnswer({index}:{index:number}){
 const item=research[index]
 return <div className="research-detail">
   <p>{item.lesson}</p><p>{item.trade}</p>
   <div className="source-links">
     <a href={'https://github.com/0xMudit/CROWD/blob/main/'+item.code}>{item.link} ↗</a>
     {item.url&&<a href={item.url}>{item.source} ↗</a>}
     {item.extraUrl&&<a href={item.extraUrl}>{item.extra} ↗</a>}
   </div>
 </div>
}

export default function Docs(){
 const [hash,choose]=useState(location.hash.slice(1)||(location.pathname.startsWith('/benchmarks')?'results':'')),[query,search]=useState('')
 const topic=topics.find(t=>t[0]===hash)??topics[0]
 const [id,title,Icon,lead,action,url,sections]=topic
 const term=query.trim().toLowerCase()
 const matches=topics.filter(t=>[t[1],t[3],...t[6].flat(),t[0]==='engineering'?JSON.stringify(research):''].join(' ').toLowerCase().includes(term))
 useEffect(()=>{
   const change=()=>{choose(location.hash.slice(1)||(location.pathname.startsWith('/benchmarks')?'results':''));search('');window.scrollTo({top:0,behavior:'instant'})}
   window.addEventListener('hashchange',change)
   return ()=>window.removeEventListener('hashchange',change)
 },[])
 useEffect(()=>{document.title=title+' · CROWD Docs'},[title])
 return <><div className="manual">
 <header><a href="/" className="wordmark"><img src="/favicon.svg" alt=""/>CROWD</a><b>Docs</b><a href="/">Marketplace <ArrowRight size={16}/></a></header>
 <main>
 <aside><label><Search size={17}/><input type="search" placeholder="Search the guides" aria-label="Search guides" value={query} onChange={e=>search(e.target.value)}/></label>
 <select aria-label="Guide topic" value={id} onChange={e=>{search('');location.hash=e.target.value}}>{topics.map(([k,name])=><option key={k} value={k}>{name}</option>)}</select>
 <nav aria-label="Guide topics">{topics.map(([k,name,Symbol])=><a key={k} href={'#'+k} onClick={()=>search('')} aria-current={id===k&&!term?'page':undefined}><Symbol size={18}/>{name}</a>)}</nav></aside>
 {term?<article><h1>Search results</h1><p role="status">{matches.length?matches.length+(matches.length===1?' matching guide':' matching guides'):'No guides found. Try “bid”, “wallet” or “seller”.'}</p>
 {matches.map(([k,name,,summary])=><a className="result" key={k} href={'#'+k} onClick={()=>search('')}><h2>{name}</h2>{summary}</a>)}
 <button onClick={()=>search('')}>Clear search</button></article>:
 <article>{id==='start'?<PictureStory/>:<div className="guide-intro"><div><small><Icon size={19}/> CROWD GUIDE</small><h1>{title}</h1><p>{lead}</p>
 <a href={url}>{action}<ArrowRight size={17}/></a>
 </div><TopicPicture topic={id}/></div>}
 {id==='engineering'&&<><BidExample/><Diagram type="bid-flow"/></>}
 {id==='scale'&&<ScaleLab guide/>}
 {id==='results'&&<Evidence/>}
 {['start','engineering','results'].includes(id)&&<a className="scale-link" href="#scale">Explore the 1M request design target <ArrowRight size={17}/></a>}
 {id==='developers'&&<Diagram type="architecture"/>}
 {id==='start'&&<ScreenTour/>}
 {sections.map(([heading,copy],i)=><section key={heading}><h2>{heading}</h2><p>{copy}</p>
 {id==='engineering'&&<ResearchAnswer index={i}/>}
 {id==='bidding'&&i===1&&<Calculator/>}
 {id==='developers'&&i===1&&<a href="/v1/auctions?max_price=2000&sort=price_asc&page_size=5" target="_blank" rel="noreferrer">Open example JSON ↗</a>}</section>)}
 {id==='scale'&&<div className="source-links">
   <a href="https://doi.org/10.1287/opre.9.3.383">Little’s law ↗</a>
   <a href="https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS">PostgreSQL row locks ↗</a>
   <a href="https://sre.google/sre-book/handling-overload/">Google SRE on overload ↗</a>
   <a href="https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/">AWS on retries ↗</a>
 </div>}
 <div className="trail">{topics.map(([k,name],i)=>Math.abs(i-topics.indexOf(topic))===1&&<a key={k} href={'#'+k}>{i<topics.indexOf(topic)?'← '+name:name+' →'}</a>)}</div>
 </article>}
 </main></div><Footer/></>
}
