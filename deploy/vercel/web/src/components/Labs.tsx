import Footer from './Footer'
import Assistant from './Assistant'
import './labs.css'

const routes = [
  ['/ml-lab','Shopping assistant'],
  ['/system-design','System design'],
  ['/benchmarks','Benchmarks'],
]

export default function Labs({path}:{path:string}){
  return <><main className="labs">
    <header><a className="wordmark" href="/"><img src="/favicon.svg" alt=""/>CROWD</a><a href="/docs">Docs</a><a href="/">Marketplace ↗</a></header>
    <nav aria-label="Engineering labs">{routes.map(([url,name])=>
      <a key={url} href={url} aria-current={url===path?'page':undefined}>{name}</a>)}</nav>
    <Assistant/>
  </main><Footer/></>
}
