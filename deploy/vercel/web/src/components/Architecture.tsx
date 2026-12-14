import { ScaleLab } from './ScaleLab'
import { Diagram } from './Evidence'
import { useEffect, useState } from 'react'
import {
  ArrowRight, ArrowUpRight, BookOpen, Braces, Camera, ChartNoAxesCombined,
  CheckCheck, ChevronLeft, ChevronRight, Code2, Database, FileCheck2, Gavel,
  Layers3, ListFilter, LockKeyhole, Monitor, PackageCheck, ScanSearch, Search,
  Server, ShieldCheck, SlidersHorizontal, Sparkles, Timer, WandSparkles,
} from 'lucide-react'
import { Button } from './ui/button'
import Footer from './Footer'
import StackArt from './StackArt'
import './architecture.css'

const github = 'https://github.com/0xMudit/CROWD'
const flows = [
  {
    id: 'bidding', label: 'Bid integrity', icon: Gavel,
    title: 'How a bid becomes a winning order',
    href: '/docs#engineering', more: 'Try the bid example',
    steps: [
      [Monitor, 'Web client', 'React · TypeScript', 'A buyer bids ₹2,000',
        'The browser sends 200,000 paise and a unique retry key. It checks the listing every five seconds so the buyer can see when the price changes.',
        'POST', '/v1/auctions/{id}/bids', 'web/src/components/AuctionDetail.tsx'],
      [Server, 'Auction API', 'FastAPI · Vercel', 'The API checks the request',
        'The server checks the buyer’s session and prevents sellers from bidding on their own listings. If a reply was lost, the same key and amount recover the original receipt.',
        'Header', 'Idempotency-Key', 'web/src/lib/api.ts'],
      [Database, 'Database', 'PostgreSQL · Supabase', 'Two buyers see the same minimum',
        'A row lock lets one transaction update this auction at a time. Once the first ₹2,000 bid commits, the next buyer needs ₹2,100. Other auctions can accept bids independently.',
        'SQL', 'SELECT … FOR UPDATE', 'backend/crowd/services.py'],
      [PackageCheck, 'Settlement', 'Practice order', 'The clock runs out',
        'Catalog and order requests trigger settlement in small batches. If the highest eligible bid meets the reserve, the winner receives a practice order. No money changes hands.',
        'Outcome', 'Order or no sale', 'api/index.py'],
    ],
  },
  {
    id: 'recommendations', label: 'Recommendations', icon: Sparkles,
    title: 'How a save shapes your next suggestion',
    href: '/docs#learning', more: 'Explore personalization',
    steps: [
      [Monitor, 'Session picks', 'On this device', 'A shopper saves a watch',
        'With personalization enabled, a small logistic model updates category and price preferences as the buyer views, saves or bids. These session picks work without saving a profile on the server.',
        'Signals', 'View · Save · Bid', '/mobile/shared/discovery.ts'],
      [LockKeyhole, 'Consent', 'Account opt-in', 'The buyer chooses what carries over',
        'Account picks are optional. With consent, the service keeps up to 200 signals and ranks using the last 30 days. Turning it off deletes those signals and the experiment assignment.',
        'History', 'Up to 200 signals', 'backend/crowd/discovery_api.py'],
      [SlidersHorizontal, 'Ranking', 'Rocchio model', 'Older interests fade',
        'The service compares up to 500 eligible listings with a profile built from words, category, condition and price. An interaction from a week ago counts half as much as a new one.',
        'Half-life', '7 days', 'backend/crowd/discovery_api.py'],
      [ChartNoAxesCombined, 'A/B test', 'Ranking comparison', 'Do more varied picks help?',
        'An account ID assigns one of two rankings. One introduces other categories after two similar items. The admin report compares how often buyers open a first-set pick within 24 hours.',
        'Measure', 'Opens within 24 hours', 'backend/crowd/insights.py'],
    ],
  },
  {
    id: 'search', label: 'Search', icon: Search,
    title: 'How a word or a photo finds a listing',
    href: '/docs#search', more: 'Read the search guide',
    steps: [
      [ScanSearch, 'Search input', 'Words or image', 'A buyer looks for a watch',
        'Type “ghadi under ₹5000” or choose a still image up to 2 MB. The two search modes run inside the API without an external image or language service.',
        'Input', 'Text or photo', 'web/src/components/SearchTools.tsx'],
      [Camera, 'Matching', 'Concepts · Pixels', 'Each input takes its own path',
        'A dictionary connects Hindi, Hinglish and English terms and extracts a price limit. For a photo, the API checks the file and compares colour layout and changes in brightness with cover images.',
        'Processing', 'In memory', 'backend/crowd/find.py'],
      [ListFilter, 'Results', 'Live listings', 'Only available lots appear',
        'Photo search checks up to 100 live, visible candidates. It drops weak matches and returns up to six listings. Visual similarity cannot establish whether a product is authentic.',
        'Photo matches', 'Up to 6 listings', 'backend/crowd/find.py'],
    ],
  },
  {
    id: 'models', label: 'Model operations', icon: Layers3,
    title: 'How a price estimate reaches the seller',
    href: '/docs#engineering', more: 'Read the research',
    steps: [
      [Database, 'Training data', 'Faker · Offline', 'Start with synthetic sales',
        'Each of eight categories gets 96 training examples and 24 held back for evaluation. These generated sales stay separate from live auction records.',
        'Dataset', '960 synthetic sales', '/backend/crowd/train_demo.py'],
      [FileCheck2, 'Model registry', 'MLflow · Local', 'Record what changed',
        'The training script logs parameters and evaluation errors. A versioned JSON file carries the coefficients and a SHA-256 digest. The admin view shows a read-only snapshot.',
        'Artifact', 'Versioned weights', '/backend/crowd/registry.py'],
      [WandSparkles, 'Forecast', 'Regression', 'Suggest a closing price',
        'The model uses starting price and item condition to estimate the closing price. Its mean absolute error on synthetic examples is ₹3,983.78. Estimates cannot change bids or decide winners.',
        'Use', 'Seller guidance only', '/backend/crowd/pricing.py'],
      [ShieldCheck, 'Review', 'Admin report', 'Keep review separate from pricing',
        'The dashboard also flags bursts of bids and concentrated activity. After 20 prior lots, a statistical check compares activity with its usual range. A flag never triggers an automatic penalty.',
        'Decision', 'Human review', 'backend/crowd/insights.py'],
    ],
  },
] as const

const flowIndex = () => Math.max(0, flows.findIndex(flow => flow.id === window.location.hash.slice(1)))

export default function Architecture() {
  const [index, choose] = useState(flowIndex)
  const [step, inspect] = useState(0)
  const flow = flows[index]
  const [Icon, , , title, copy, key, value, source] = flow.steps[step]
  const end = step === flow.steps.length - 1
  const path = source.startsWith('/') ? source : '/deploy/vercel/' + source

  useEffect(() => {
    document.title = 'Inside CROWD · System architecture'
    function sync() { choose(flowIndex()); inspect(0) }
    if (window.location.hash === '#scale') document.getElementById('scale')?.scrollIntoView?.()
    window.addEventListener('hashchange', sync)
    return () => window.removeEventListener('hashchange', sync)
  }, [])

  return <>
    <main className="atlas">
      <nav aria-label="Project">
        <a href="/" className="atlas-brand"><img src="/favicon.svg" alt=""/>CROWD</a>
        <a href="/docs"><BookOpen/> Docs</a>
        <a href={github}><Code2/> GitHub</a>
        <a className="atlas-open" href="/">Marketplace <ArrowUpRight/></a>
      </nav>
      <header>
        <div className="atlas-intro">
          <div className="atlas-kicker"><Layers3/> System architecture</div>
          <h1>Inside <span>CROWD</span></h1>
          <p>Follow a bid from the browser to the winning order. See how CROWD finds listings, suggests items and estimates prices.</p>
          <div className="atlas-cta"><a className="scale-link" href="#scale">Explore the 1M target <ArrowRight/></a><a href="/docs#engineering">Engineering Q&amp;A <ArrowRight/></a></div>
        </div>
        <StackArt/>
      </header>
      <div className="atlas-nav" role="group" aria-label="System flows">
        {flows.map(({id, label, icon: Symbol}, i) =>
          <button key={id} aria-pressed={index === i} onClick={() => {
            if (index !== i) window.location.hash = id
          }}><Symbol/>{label}</button>
        )}
      </div>
      <section className="atlas-board" aria-label={flow.label}>
        <div className="atlas-heading">
          <div><small>Flow 0{index + 1} / 04</small><h2>{flow.title}</h2></div>
          <div className="atlas-move">
            <Button variant="outline" aria-label="Previous step" disabled={!step} onClick={() => inspect(step - 1)}><ChevronLeft/></Button>
            <Button variant="outline" aria-label={end ? 'Restart flow' : 'Next step'} onClick={() => inspect(end ? 0 : step + 1)}>
              {end ? 'Restart' : 'Next step'} <ChevronRight/>
            </Button>
          </div>
        </div>
        <div className="atlas-map" role="group" aria-label="Choose a step">
          {flow.steps.map(([Symbol, name, tech], i) =>
            <div key={name} data-order={i} className={'atlas-stage' + (i < step ? ' visited' : '')}>
              <button aria-pressed={i === step} onClick={() => inspect(i)}>
                <span className="atlas-symbol"><Symbol/></span>
                <span><strong>{name}</strong><small>{tech}</small></span>
              </button>
              {i < flow.steps.length - 1 && <span className="atlas-wire" aria-hidden="true"><ChevronRight/></span>}
            </div>
          )}
        </div>
        <article aria-live="polite" aria-atomic="true" data-order={step}>
          <div className="atlas-info">
            <small><Icon/> Step 0{step + 1} of 0{flow.steps.length}</small>
            <h3>{title}</h3>
            <p>{copy}</p>
          </div>
          <div className="atlas-inspect">
            <small><Braces/>{key}</small><code>{value}</code>
            <a href={github + '/blob/main' + path}>View source <ArrowUpRight/></a>
          </div>
        </article>
      </section>
      <div className="atlas-notes">
        <a href={flow.href}><BookOpen/>{flow.more}<ArrowRight/></a>
        <a href="/docs#results"><Timer/>Test results<ArrowUpRight/></a>
        <a href={github + '/blob/main/backend/tests/test_marketplace.py'}><CheckCheck/>Auction tests<ArrowUpRight/></a>
      </div>
    <Diagram type="architecture"/>
    <ScaleLab/>
    </main>
    <Footer/>
  </>
}
