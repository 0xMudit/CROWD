import { useState } from 'react'
import { ArrowUpRight, ChartColumn } from 'lucide-react'
import results from '../metrics.json'
import './evidence.css'

const repo = 'https://github.com/0xMudit/CROWD'
const seconds = (ms: number) => (ms / 1000).toFixed(2) + ' s'
const total = results.suites.reduce((sum, test) => sum + test.passed, 0)

export function Diagram({ type }: { type: 'architecture' | 'bid-flow' }) {
  const map = type === 'architecture'
  const src = '/guide/' + type + '.svg'
  const alt = map
    ? 'Hosted React calls FastAPI on Vercel and PostgreSQL on Supabase. The local Expo and web clients use a separate API and database.'
    : 'The original key and amount return a receipt. A stale price or a changed amount using the same key returns a conflict.'
  return <figure className="system-figure">
    <a href={src} target="_blank" rel="noreferrer"><img src={src} alt={alt}/></a>
    <figcaption>{map ? 'The live demo and local development stack keep their data separate.' :
      'A receipt confirms the original offer. A new price needs a new request.'}
      <a href={src} target="_blank" rel="noreferrer">Open diagram <ArrowUpRight size={15}/></a>
    </figcaption>
  </figure>
}

export default function Evidence() {
  const [current, select] = useState(2)
  const run = results.workloads[current]
  const timings = [
    ['Median', run.latencyMs.p50], ['95th percentile', run.latencyMs.p95],
    ['99th percentile', run.latencyMs.p99], ['Longest wait', run.latencyMs.max],
  ] as const
  return <div className="evidence">
    <small><ChartColumn size={17}/> Test report · 14 Dec 2026</small>
    <h2>{total} passing tests across three suites</h2>
    <p>Each row links to its GitHub Actions run. Bar lengths show each suite’s share of the test count.</p>
    {results.suites.map(test =>
      <a key={test.run} className="suite-row" href={repo + '/actions/runs/' + test.run}>
        <b>{test.name}</b><span className="meter"><i style={{width: 100 * test.passed / total + '%'}}/></span>
        <strong>{test.passed} passed <ArrowUpRight size={16}/></strong><span>{test.detail}</span>
      </a>
    )}
    <h2>What happens when buyers compete?</h2>
    <p>Choose a recorded local run. The test script retries at the new minimum after a price conflict. In the app, the buyer decides.</p>
    <div className="workloads" role="group" aria-label="Load test runs">
      {results.workloads.map((r,i) => <button key={r.name} aria-pressed={current===i} onClick={() => select(i)}>
        {r.bidders} buyers · {r.auctions} {r.auctions===1?'lot':'lots'}<span>Up to {r.concurrency} requests at once</span>
      </button>)}
    </div>
    <div className="run-detail" aria-live="polite" aria-atomic="true">
      <div className="outcomes">
        <span><b>{run.outcomes.accepted}</b>Accepted bids</span>
        <span><b>{run.outcomes.conflict_retries}</b>Conflict retries</span>
        <span><b>{run.outcomes.errors}</b>Final errors</span>
      </div>
      <h3>Time to an accepted bid</h3>
      {timings.map(([name,value]) => <div className="time-row" key={name}>
        <span>{name}</span><span className="meter"><i style={{width: 100*value/45000 + '%'}}/></span><b>{seconds(value)}</b>
      </div>)}
      <p>In this run, 95% of bidders had an accepted bid within {seconds(run.latencyMs.p95)}, including waits and retries. The recorded price and leader matched the highest bid on {run.verifiedAuctions} of {run.auctions} auctions.</p>
    </div>
    <p>These runs used different conditions. The 20-request run shared a machine with other builds. All three runs passed the bid checks. Public traffic capacity remains unmeasured.</p>
    <a className="run-link" href={repo + '/blob/main/docs/performance-testing.md'}>Method and limitations ↗</a>
  </div>
}
