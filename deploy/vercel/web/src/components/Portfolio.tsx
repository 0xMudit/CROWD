import { useState, useRef } from 'react'
import {
  ArrowUpRight, ArrowRight, BookOpen, ChartColumn, CheckCheck, ChevronDown, ChevronLeft,
  ChevronRight, Code2, Database, Gavel, Layers, RotateCcw, ShoppingBag, Store,
} from 'lucide-react'
import metrics from '../metrics.json'
import './portfolio.css'
import './campaign.css'

const repo = 'https://github.com/0xMudit/CROWD'
const testCount = metrics.suites.reduce((sum, item) => sum + item.passed, 0)
const steps = [
  ['01', 'Two buyers bid ₹2,000', 'Both buyers see the same minimum. Their requests reach the API with different retry keys.'],
  ['02', 'One bid takes the lead', 'PostgreSQL locks this auction while the first valid bid commits. The next buyer sees a higher minimum.'],
  ['03', 'A retry returns the same bid', 'The first response gets lost. Resending the same amount and key returns the recorded bid without adding another.'],
] as const

const campaigns = [
  {
    id: 'marketplace', label: 'Auction marketplace', icon: Gavel,
    title: 'Two bids.', highlight: 'One winner.',
    copy: 'Try a live practice auction as a buyer, seller or admin. No sign-up needed.',
    action: 'Try the demo', href: '', secondary: 'Architecture', link: '/architecture', symbol: Layers,
    alt: 'Asha and Dev with their phones and the yellow headphones up for auction.',
  },
  {
    id: 'seller', label: 'Seller studio', icon: Store,
    title: 'Your listing.', highlight: 'Your rules.',
    copy: 'Add photos, set a starting price and track bids in your seller dashboard.',
    action: 'Try selling', href: '/account#sell', secondary: 'Seller guide', link: '/docs#selling', symbol: BookOpen,
    alt: 'Dev photographs a red sneaker for his listing.',
  },
  {
    id: 'buyer', label: 'Buyer experience', icon: ShoppingBag,
    title: 'Signal lost.', highlight: 'Bid saved.',
    copy: 'Asha’s phone goes offline. Did her ₹2,000 bid count? Trace the retry.',
    action: 'Follow the bid', href: '/docs#engineering', secondary: 'Test results', link: '/docs#results', symbol: ChartColumn,
    alt: 'Asha smiles at her phone while wearing yellow headphones.',
  },
] as const

export function Portfolio({ signIn }: { signIn: () => void }) {
  const [index, select] = useState(0)
  const [step, setStep] = useState(0)
  const [expanded, toggle] = useState(false)
  const start = useRef<{x: number, y: number} | null>(null)
  const slide = campaigns[index]
  const [number, title, explanation] = steps[step]
  const move = (offset: number) => select(i => (i + campaigns.length + offset) % campaigns.length)

  return <section className="campaign" aria-label="CROWD highlights">
    <div className="campaign-banner" data-theme={slide.id} role="region" aria-roledescription="carousel"
      aria-label="Featured experiences"
      onTouchStart={event => {
        const touch = event.touches[0]
        start.current = event.touches.length === 1 ? { x: touch.clientX, y: touch.clientY } : null
      }}
      onTouchCancel={() => { start.current = null }}
      onTouchEnd={event => {
        if (!start.current) return
        const touch = event.changedTouches[0]
        const x = touch.clientX - start.current.x
        const y = touch.clientY - start.current.y
        start.current = null
        if (Math.abs(x) > 50 && Math.abs(x) > Math.abs(y)*1.5) move(x < 0 ? 1 : -1)
      }}>
      <div className="campaign-art">
        <img key={slide.id} src={'/campaign/'+slide.id+'.webp'} alt={slide.alt}
          fetchPriority="high" decoding="async"/>
      </div>
      <div className="campaign-copy" aria-live="polite" aria-atomic="true">
        <div className="campaign-eyebrow"><slide.icon aria-hidden="true"/>{slide.label}</div>
        <h1>{slide.title} <span>{slide.highlight}</span></h1>
        <p>{slide.copy}</p>
        <div className="campaign-actions">
          {slide.href ? <a className="launch" href={slide.href}>{slide.action}<ArrowRight/></a> :
            <button className="launch" type="button" onClick={signIn}>{slide.action}<ArrowRight/></button>}
          <a className="more" href={slide.link}><slide.symbol aria-hidden="true"/>{slide.secondary}</a>
        </div>
      </div>
      <div className="campaign-controls">
        <button aria-label="Previous banner" onClick={() => move(-1)}><ChevronLeft/></button>
        <div className="campaign-dots" role="group" aria-label="Choose a banner">
          {campaigns.map(({id,label},i) => <button key={id} aria-pressed={index===i}
            aria-label={label} onClick={() => select(i)}/>)}
        </div>
        <button aria-label="Next banner" onClick={() => move(1)}><ChevronRight/></button>
      </div>
    </div>
    <div className="campaign-links">
      <button aria-expanded={expanded} aria-controls="bid-story" onClick={() => toggle(!expanded)}>
        <Database/>Bid walkthrough<ChevronDown className="link-end" />
      </button>
      <a href="/docs#results"><CheckCheck/><span>{testCount} <span className="optional">passing </span>tests</span><ArrowUpRight className="link-end"/></a>
      <a href={repo}><Code2/><span><span className="optional">Source on </span>GitHub</span><ArrowUpRight className="link-end"/></a>
    </div>
    <div className="campaign-story" hidden={!expanded} id="bid-story">
      <div aria-live="polite" aria-atomic="true">
        <small>Step {number} / 03</small>
        <strong>{title}</strong><p>{explanation}</p>
      </div>
      <button type="button" onClick={() => setStep((step + 1) % steps.length)}>
        {step === 2 ? <>Replay <RotateCcw/></> : <>Next step <ArrowRight/></>}
      </button>
    </div>
  </section>
}

const screens = [
  ['marketplace', 'Marketplace', 'Web', 'Browse live auctions, compare the current bid and open an item.'],
  ['seller', 'Seller profile', 'Web', 'Explore a seller’s listings, reviews, follow button and chat.'],
  ['mobile-browse', 'Explore', 'Expo', 'Browse categories and prices in the React Native app.'],
  ['mobile-auction', 'Auction', 'Expo', 'Check the price, remaining time and similar auctions.'],
] as const

export function ScreenTour() {
  const [selected, select] = useState(0)
  const [file, title, platform, caption] = screens[selected]
  const url = '/screens/' + file + '.jpg'
  return <div className="tour">
    <div className="tour-links">
      <a href="/architecture">Explore the architecture <ArrowUpRight size={16}/></a>
      <a href={repo}>GitHub <ArrowUpRight size={16}/></a>
      <a href={repo + '/blob/main/backend/crowd/services.py'}>Bid logic <ArrowUpRight size={16}/></a>
      <a href={repo + '/blob/main/backend/tests/test_marketplace.py'}>Tests <ArrowUpRight size={16}/></a>
    </div>
    <h2>Web &amp; mobile tour</h2>
    <div className="screen-picker" role="group" aria-label="Choose a screenshot">
      {screens.map(([key, label, type], i) => <button key={key} aria-pressed={i === selected} onClick={() => select(i)}>{type} · {label}</button>)}
    </div>
    <figure>
      <a href={url} target="_blank" rel="noreferrer" aria-label={'Open full screenshot of ' + title}>
        <img key={file} src={url} alt={title + ' — ' + caption} className={platform === 'Expo' ? 'phone-shot' : ''}/>
      </a>
      <figcaption aria-live="polite">{caption} {platform === 'Expo' && 'Captured with Expo for web.'}</figcaption>
    </figure>
    <section className="tour-evidence">
      <h2>How do we know the right bid wins?</h2>
      <p>In a local test, 100 synthetic buyers competed across 10 auctions. With 20 requests in flight at a time, 136 conflicts required a retry. Each auction finished the test with the correct leader and price.</p>
      <a href={repo + '/blob/main/docs/performance-testing.md'}>Read the results and limitations ↗</a>
    </section>
  </div>
}
