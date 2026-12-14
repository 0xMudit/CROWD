import { useState } from 'react'
import { ArrowUpRight, ArrowRight, Database, Code2, Layers, RotateCcw } from 'lucide-react'
import './portfolio.css'

const repo = 'https://github.com/0xMudit/CROWD'
const steps = [
  ['01', 'Two buyers bid ₹2,000', 'Both buyers see the same minimum. Their requests reach the API with different retry keys.'],
  ['02', 'One bid takes the lead', 'PostgreSQL locks this auction while the first valid bid commits. The next buyer sees a higher minimum.'],
  ['03', 'A retry returns the same bid', 'The first response gets lost. Resending the same amount and key returns the recorded bid without adding another.'],
] as const

export function Portfolio({ signIn }: { signIn: () => void }) {
  const [step, setStep] = useState(0)
  const [number, title, explanation] = steps[step]
  return <section className="showcase" aria-label="Project overview">
    <div className="showcase-copy">
      <div className="folio-label"><i/> Full-stack auction marketplace</div>
      <h1>Two bids. <em>One winner.</em></h1>
      <p>Try an Indian auction as a buyer, seller or admin. See how CROWD handles competing bids, dropped connections and last-second offers.</p>
      <div className="folio-actions">
        <button onClick={signIn}>Try the demo <ArrowRight size={16}/></button>
        <a href="/architecture"><Layers size={16}/>Architecture</a>
        <a href={repo}><Code2 size={17}/>GitHub</a>
      </div>
    </div>
    <div className="bid-story">
      <div className="folio-label"><Database size={15}/> Bid walkthrough <span>{number} / 03</span></div>
      <div aria-live="polite" aria-atomic="true"><strong>{title}</strong><p>{explanation}</p></div>
      <div className="trace-foot">
        <div>{steps.map(([id], i) => <i key={id} className={i <= step ? 'on' : ''}/>)}</div>
        <button onClick={() => setStep((step + 1) % steps.length)}>
          {step === 2 ? <>Replay <RotateCcw size={14}/></> : <>Next step <ArrowRight size={15}/></>}
        </button>
      </div>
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
