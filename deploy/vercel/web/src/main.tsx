import React from 'react'
import ReactDOM from 'react-dom/client'
import Labs from './components/Labs'
import Docs from './components/Docs'
import App from './App'
import Architecture from './components/Architecture'

import './mono.css'

const path = window.location.pathname.replace(/\/$/,'')
const screen = path === '/docs' || path === '/benchmarks' ? <Docs/> :
  path === '/architecture' || path === '/system-design' ? <Architecture/> :
  ['/ml-lab'].includes(path) ? <Labs path={path}/> : <App/>

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>{screen}</React.StrictMode>,
)
