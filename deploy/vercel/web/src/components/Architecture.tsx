import {useEffect,useState} from "react"
import {Button} from "./ui/button"
import {ArrowDown, Layers3} from "lucide-react"
import Footer from './Footer'
const flows=[
 {name:"Bid integrity",title:"Two bidders. One winning price.",lead:"Follow a bid from the browser to the winning order.",steps:[
 ["01","React web client","A confirmed bid includes an amount in integer paise and a unique retry key. The client polls the lot every five seconds."],
 ["02","Vercel · FastAPI","The practice API validates the session and request, checks the retry key and rejects bids from the seller."],
 ["03","Supabase · PostgreSQL","A row lock serializes writes to the same auction. The transaction checks the current minimum, records the bid and updates the leader. Other lots can proceed independently."],
 ["04","Settlement","Requests for the catalog or orders trigger bounded settlement. The highest valid bid wins once the timer expires and the reserve is met. Checkout is simulated."]]},
 {name:"Recommendations",title:"Two ways to learn preferences.",lead:"A temporary spotlight and an optional cross-device profile use different models.",steps:[
 ["01","Session spotlight","Online logistic regression updates category and price-band weights on this device. Views, saves, bids and explicit feedback adjust the spotlight."],
 ["02","Consent boundary","Enable account picks to retain up to 200 interaction signals. The ranking window covers the last 30 days. Turning it off removes these signals and the experiment assignment."],
 ["03","Rocchio ranking","Title tokens, category, condition and price form a preference vector. A seven-day half-life discounts older signals. The service scores up to 500 eligible lots."],
 ["04","A/B measurement","UUID parity assigns relevance or variety. Variety promotes other categories after two similar items. The admin view compares accounts opening a first-set pick within 24 hours."]]},
 {name:"Search",title:"Explore by words or pixels.",lead:"Two lightweight matchers run inside the API without an external inference service.",steps:[
 ["01","Concept search","A small dictionary maps Hindi, Hinglish and English terms to common product concepts. Price phrases limit candidates."],
 ["02","Image processing","The API validates a still image of up to 2 MB, normalizes it in memory and compares its colour layout and brightness gradients with catalog covers."],
 ["03","Candidate selection","Search checks live, visible lots. Photo matching scans up to 100 candidates, rejects distant matches and returns up to six results. It cannot authenticate products."]]},
 {name:"Model operations",title:"From training to review.",lead:"The price model is trained offline. Inference and aggregate monitoring run on Vercel.",steps:[
 ["01","Faker · 960 sales","Eight categories each have 96 training sales and 24 holdout sales. Generated examples stay separate from the auction database."],
 ["02","MLflow · Local registry","The training script logs parameters and holdout errors. A versioned JSON file with a SHA-256 digest carries coefficients to the release. Admin shows a read-only registry snapshot."],
 ["03","Seller forecast","A regularized regression estimates log closing-price uplift from item condition and starting price. Its synthetic mean absolute error is ₹3,983.78. It never sets the winner or changes a bid."],
 ["04","Bidding review","The admin report flags bursts and concentrated activity. With at least 20 prior lots, a median absolute deviation baseline adds an anomaly check. Signals do not trigger penalties."]]}
]
export default function Architecture(){
 const [active,set]=useState(0),flow=flows[active]
 useEffect(()=>{document.title="CROWD · System architecture"},[])
 return <><main className="arch">
 <nav><a href="/" className="arch-logo">CROWD<span>.</span></a><a href="/docs">Docs</a><a href="https://github.com/0xMudit/CROWD">GitHub</a><a href="/">Explore auctions →</a></nav>
 <header><p><Layers3 size={18}/> SYSTEM ARCHITECTURE</p><h1>Inside CROWD</h1><div>India-first practice auctions on Vercel, backed by FastAPI and PostgreSQL. Select a flow to see how the system handles it.</div></header>
 <div className="arch-tabs">{flows.map((f,i)=><Button key={f.name} variant="ghost" aria-pressed={i===active} onClick={()=>set(i)}>{f.name}</Button>)}</div>
 <section aria-live="polite"><aside><p>FLOW / 0{active+1}</p><h2>{flow.title}</h2><div>{flow.lead}</div></aside>
 <div>{flow.steps.map(([id,title,copy],i)=><div key={title}>{i>0&&<ArrowDown className="flow-arrow"/>}<article><span>{id}</span><div><h3>{title}</h3>{copy}</div></article></div>)}</div></section>
 </main><Footer/></>
}
