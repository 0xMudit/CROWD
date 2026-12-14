import React from 'react'
import ReactDOM from 'react-dom/client'
import Docs from './components/Docs'
import App from './App'
import Architecture from './components/Architecture'

import './mono.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    {window.location.pathname.replace(/\/$/,"")==="/architecture"?<Architecture/>:window.location.pathname.replace(/\/$/,"")==="/docs"?<Docs/>:<App/>}
  </React.StrictMode>,
)
