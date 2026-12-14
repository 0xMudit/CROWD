import { useState } from 'react'
import { ArrowRight, ArrowUpRight, Gauge, RotateCcw, Database, Globe, Layers3 } from 'lucide-react'
import metrics from '../metrics.json'
import { scenarios, failures, splitLoad } from './scale'
import './scale.css'

const repo = 'https://github.com/0xMudit/CROWD/blob/main/'
const number = (n: number) => n.toLocaleString('en-US')
const runs = metrics.workloads
type Run = typeof runs[number]
const measures = [
  { title: 'Conflict retries per accepted bid', unit: '×', get: (r: Run) => r.outcomes.conflict_retries / r.outcomes.accepted },
  { title: 'P95 buyer wait', unit: ' s', get: (r: Run) => r.latencyMs.p95 / 1000 },
  { title: 'Accepted bids per second', unit: '/s', get: (r: Run) => r.outcomes.accepted / r.elapsedSeconds },
]
const controls = [['reads','Public reads'],['hit','Hits within reads'],['hot','Bids on one listing']] as const

export function ScaleLab({ guide = false }: { guide?: boolean }) {
  const [params, set] = useState(scenarios[0])
  const [size, resize] = useState(1_000_000)
  const [selected, inspect] = useState(0)
  const [metric, plot] = useState(0)
  const { edge, misses, bids, busy, origin } = splitLoad(size, params.reads, params.hit, params.hot)
  const series = measures[metric]
  const max = Math.max(...runs.map(series.get))
  const [,question,today,next,file] = failures[selected]
  const parts = [
    ['Edge hits', edge, '#b3e4c1'], ['Read misses', misses, '#82b7ff'], ['Bid writes', bids, '#ffbb7c'],
  ] as const
  return <div className="scale-lab" id="scale">
    <div className="sl-caption"><Gauge size={17}/> Capacity planning · Hypothetical</div>
    <h2>One million requests at once</h2>
    <p>Where would they go? CROWD’s largest recorded local test allowed <strong>50 simultaneous requests</strong>. One million is a design target. This model counts requests in flight and sends no traffic.</p>
    <div className="sl-panel">
      <div className="sl-presets" role="group" aria-label="Traffic scenario">
        {scenarios.map(c => <button key={c.name} aria-pressed={controls.every(([key]) => c[key] === params[key])}
          onClick={() => set(c)}>{c.name}</button>)}
        <button className="sl-reset" aria-label="Reset traffic model" onClick={() => {set(scenarios[0]);resize(1_000_000)}}><RotateCcw size={16}/></button>
      </div>
      <div className="sl-model">
        <div className="sl-inputs">
          <label>In flight <b>{number(size)}</b>
            <input type="range" aria-label="Requests in flight" min="10000" max="1000000" step="10000" value={size}
              onChange={e=>resize(Number(e.target.value))}/></label>
          {controls.map(([key,label]) => <label key={key}>{label}<b>{params[key]}%</b>
            <input type="range" aria-label={label} aria-valuetext={params[key]+'%'} min="0" max="100" value={params[key]}
              onChange={e=>set({...params,[key]:Number(e.target.value)})}/></label>)}
        </div>
        <div className="sl-graph" aria-live="polite" aria-atomic="true">
          <div className="sl-caption">Proposed routing</div>
          <strong>{number(origin)}</strong> <span>requests reach the API</span>
          <div className="sl-track" aria-hidden="true">{parts.map(([label,n,color]) =>
            <i key={label} style={{width:100*n/size+'%',background:color}}/>)}</div>
          {parts.map(([label,n,color]) => <div className="sl-key" key={label}>
            <i style={{background:color}}/>{label}<b>{number(n)}</b></div>)}
          <div className="sl-hot"><ArrowRight size={16}/><span>Of those bids, <b>{number(busy)}</b> compete for one listing.</span></div>
        </div>
      </div>
      <p>Only public reads and bid attempts are modeled. Hits finish at a proposed edge cache. Misses and every bid reach the API. Retries, chat and uploads are excluded.</p>
    </div>
    <div className="sl-caption">Proposed architecture · Request paths</div>
    <h3>Which work needs a lock?</h3>
    <div className="sl-routes">
      {([
        [Globe, 'Public cache hit', edge, 'Edge cache', 'Return summary', 'No database call'],
        [Layers3, 'Public cache miss', misses, 'Read API', 'Search index', 'Refresh summary'],
        [Database, 'Bid attempt', bids, 'Admission check', 'Auction partition', 'Lock and validate'],
      ] as const).map(([Icon, name, count, ...steps]) =>
        <div key={name} className="sl-route" data-empty={count === 0}>
          <strong><Icon size={19}/>{name}<b>{number(count)}</b></strong>
          {steps.map(step=><span key={step}><ArrowRight size={16}/>{step}</span>)}
        </div>)}
    </div>
    <p>Reads may lag behind. A bid needs the current minimum, deadline and leader in one transaction. Spread separate auctions across writers but keep bids for one listing ordered.</p>
    <div className="sl-caption sl-recorded">Measured locally · December 2026</div>
    <h3>What happened under contention?</h3>
    <div className="sl-presets" role="group" aria-label="Compare local runs">
      {['Retries per bid','P95 wait','Bids per second'].map((m,i)=>
        <button key={m} aria-pressed={metric===i} onClick={()=>plot(i)}>{m}</button>)}
    </div>
    <div className="sl-bars" aria-live="polite">
      <strong>{series.title}</strong>
      {runs.map(r=><div className="sl-row" key={r.name}>
        <span>{r.auctions} {r.auctions===1?'lot':'lots'} · cap {r.concurrency}</span>
        <div aria-hidden="true"><i style={{width:series.get(r)*100/max+'%'}}/></div>
        <b>{series.get(r).toFixed(2)}{series.unit}</b>
      </div>)}
    </div>
    <p>One listing generated 759 conflict retries for 40 accepted bids. All 40 eventually succeeded. The runner raises its offer after a conflict, while a real buyer decides whether to bid again.</p>
    <p>Cap means the maximum simultaneous requests allowed. P95 includes waiting for a slot and retrying. These runs used different workloads and host conditions, so they cannot predict production throughput.</p>
    <div className="sl-links"><a href="/docs#results">Full test report <ArrowRight size={16}/></a>
      <a href={repo+'backend/perf/run_auction_load.py'}>Load script <ArrowUpRight size={16}/></a></div>
    <h3>Where can a marketplace break?</h3>
    <div className="sl-presets" role="group" aria-label="Marketplace failure">
      {failures.map(([name],i)=><button key={name} aria-pressed={selected===i} onClick={()=>inspect(i)}>{name}</button>)}
    </div>
    <div className="sl-answer" aria-live="polite">
      <strong>{question}</strong>
      <div className="sl-columns">
        <div><b>In CROWD today</b><p>{today}</p><a href={repo+'deploy/vercel/backend/crowd/'+file}>Inspect code <ArrowUpRight size={15}/></a></div>
        <div><b>Proposed at scale</b><p>{next}</p></div>
      </div>
    </div>
    {!guide&&<a className="sl-more" href="/docs#scale">Read the capacity plan and validation steps <ArrowRight size={17}/></a>}
  </div>
}
