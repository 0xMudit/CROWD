// Run node docs/diagrams/render.mjs to refresh the README graphics.
import { readFileSync, writeFileSync } from 'node:fs'
const { suites, workloads } = JSON.parse(readFileSync(new URL('../metrics.json', import.meta.url)))
const [blue, mint, gold, lilac] = ['#7AC8FF', '#69E4C4', '#FFD06E', '#BBA8FF']
const white = '#F6FAFF', muted = '#B8C9E3', edge = '#314963'
const escape = text => String(text).replaceAll('&','&amp;').replaceAll('<','&lt;')
const rect = (x,y,w,h,fill,r=14,stroke='none') =>
  `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}" stroke="${stroke}"/>`
const text = (x,y,value,size=22,color=white,weight=600,anchor='start') =>
  `<text x="${x}" y="${y}" font-size="${size}" fill="${color}" font-weight="${weight}" text-anchor="${anchor}">${escape(value)}</text>`
const path = (d,color=edge,width=2) =>
  `<path d="${d}" fill="none" stroke="${color}" stroke-width="${width}" stroke-linejoin="round" stroke-linecap="round"/>`
const arrow = (x,y,w) => path(`M${x} ${y}h${w}m-8 -7 8 7-8 7`,'#7593BD',2.5)
const down = (x,y) => path(`M${x} ${y}v28m-7 -8 7 8 7-8`,'#7593BD',2.5)
function save(name, title, height, content) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="${height}" viewBox="0 0 1080 ${height}" font-family="Arial, Helvetica, sans-serif" role="img">
  <title>${escape(title)}</title>
  <defs><linearGradient id="base" x2="1" y2="1"><stop stop-color="#132541"/><stop offset="1" stop-color="#09101E"/></linearGradient></defs>
  ${rect(1,1,1078,height-2,'url(#base)',24,edge)}
  ${content.join('\n  ')}
</svg>\n`
  const file = new URL(name+'.svg',import.meta.url)
  if(process.argv.includes('--check')) {
    if (readFileSync(file,'utf8').replaceAll('\r\n','\n') !== svg) throw Error('Refresh '+name+'.svg')
  } else writeFileSync(file,svg)
}
const glyphs = {
  device:'M-15 -12h30v20h-30zM0 8v6m-8 0h16',
  server:'M-14 -13h28v10h-28zM-14 3h28v10h-28zM-9 -8h2M-9 8h2',
  db:'M-13 -10a13 5 0 1 0 26 0a13 5 0 1 0 -26 0v20a13 5 0 0 0 26 0v-20M-13 0a13 5 0 0 0 26 0',
  worker:'M0 -14a14 14 0 1 0 .01 0M0 -7v8l6 4',
  phone:'M-9 -15h18v30h-18zM-2 10h4',
}
function service(x,y,icon,label,description,color) {
  return [
    rect(x,y,300,133,'#13233A',15,'#375271'),
    rect(x+17,y+17,48,48,color+'18',13),
    `<g transform="translate(${x+41} ${y+41})">${path(glyphs[icon],color,2.4)}</g>`,
    text(x+78,y+49,label,23,color,700),
    ...description.map((s,i)=>text(x+19,y+93+i*25,s,19,muted,400)),
  ]
}
save('architecture','CROWD deployment map. The hosted demo and local development environments use separate data stores.',508,[
  text(36,46,'01   /   HOSTED PRACTICE',18,blue,700),
  text(1044,46,'Vercel  +  Supabase',19,muted,500,'end'),
  ...service(36,70,'device','React web app',['Browse, list and bid','in the browser.'],blue),
  ...service(390,70,'server','FastAPI',['Check the session and','process each request.'],lilac),
  ...service(744,70,'db','PostgreSQL',['Lock one auction. Commit','the bid and its receipt.'],mint),
  arrow(342,136,41),arrow(696,136,41),
  text(36,239,'Catalog and order requests trigger settlement for due auctions.',20,muted,400),
  path('M36 264H1044'),
  text(36,306,'02   /   LOCAL DEVELOPMENT',18,gold,700),
  text(1044,306,'Separate development database',19,muted,500,'end'),
  ...service(36,330,'phone','Web or Expo',['Send practice requests','to the local API.'],blue),
  ...service(390,330,'server','Local FastAPI',['Run repeatable buyer','and seller scenarios.'],lilac),
  ...service(744,330,'db','PostgreSQL 17',['Store bids, orders and','outbox events.'],mint),
  arrow(342,396,41),arrow(696,396,41),
  text(36,492,'Local workers can close auctions and publish committed events independently.',19,muted,400),
])
function box(x,y,w,title,subtitle,color) {
  return [rect(x,y,w,92,'#112138',13,edge),text(x+w/2,y+37,title,22,color,700,'middle'),
    text(x+w/2,y+68,subtitle,18,muted,400,'middle')]
}
save('bid-flow','Three requests after Asha’s bid was committed. Replaying her original request returns a receipt. The other two requests are rejected.',452,[
  text(540,48,'Asha bids ₹2,000. Her phone loses the reply.',32,white,700,'middle'),
  text(540,84,'The database has already recorded one bid. Which request arrives next?',21,muted,400,'middle'),
  path('M540 102v17H196v7M540 119h344v7'),
  ...[196,540,884].map(x=>down(x,119)),
  ...box(36,153,320,'Asha retries ₹2,000','Same buyer, key and amount',blue),
  ...box(380,153,320,'Dev bids ₹2,000','New buyer, old price',lilac),
  ...box(724,153,320,'Asha changes to ₹2,200','Same key, different amount',gold),
  ...[196,540,884].map(x=>down(x,251)),
  ...box(36,285,320,'201  ·  Original receipt','No extra bid is created.',mint),
  ...box(380,285,320,'409  ·  Price changed','Dev can choose to bid ₹2,100.',gold),
  ...box(724,285,320,'409  ·  Key already used','A new offer needs a new key.',gold),
  text(540,424,'Asha still leads. The winner is decided when the auction closes.',21,white,600,'middle'),
])

// Bars start at zero. The workload labels use the HTTP concurrency limit.
const count = suites.reduce((sum,row)=>sum+row.passed,0)
const colors = [mint,blue,lilac]
const track = (x,y,w,h,ratio,color) =>
  [rect(x,y,w,h,'#213551',h/2),rect(x,y,w*ratio,h,color,h/2)]
const badges = suites.flatMap((row,i)=>{
  const y = 128+i*54
  return [text(42,y,row.name,21,white),...track(248,y-17,678,18,row.passed/count,colors[i]),
    text(1036,y,row.passed+' passed',19,colors[i],700,'end')]
})
save('test-runs','Passed checks by CI suite on 14 December 2026',286,[
  text(42,51,count+' passing tests across three CI suites',32,white,700),
  text(1038,49,'14 DEC 2026',17,blue,700,'end'),
  text(42,81,'Share of passing tests in the linked runs',19,muted,400),
  ...badges,
])
const seconds = ms => (ms/1000).toFixed(2)+' s'
const rows = workloads.flatMap((run,i)=>{
  const y = 185+i*102
  const {bidders, auctions, concurrency, outcomes, latencyMs} = run
  return [
    text(40,y,bidders+' bidders · '+auctions+(auctions===1?' lot':' lots'),21,white,600),
    text(40,y+28,concurrency+' in flight at most',18,muted,400),
    ...track(298,y-10,192,14,outcomes.conflict_retries/800,gold),
    text(553,y+4,outcomes.conflict_retries,20,gold,700,'end'),
    ...track(615,y-17,303,12,latencyMs.p50/45000,blue),
    ...track(615,y+14,303,12,latencyMs.p95/45000,lilac),
    text(1036,y-3,seconds(latencyMs.p50),19,blue,600,'end'),
    text(1036,y+28,seconds(latencyMs.p95),19,lilac,600,'end'),
    path(`M40 ${y+56}H1040`,'#293C55',1),
  ]
})
save('contention','Local benchmark. Three independent runs showing retry counts and elapsed time to acceptance, including queueing and retries.',532,[
  text(40,49,'How long did bidders wait?',32,white,700),
  text(40,83,'Local PostgreSQL 17  /  Synthetic bidders  /  Three separate runs',20,muted,400),
  text(40,130,'Workload',20),text(298,130,'Conflict retries',20,gold),
  text(615,130,'Median',20,blue),text(757,130,'95th percentile',20,lilac),
  ...rows,
  text(40,485,'Time includes queueing and retries. Each run used different conditions.',20,muted,400),
  text(40,515,'All three runs finished with the correct leader and highest price on every auction.',19,mint,600),
])
