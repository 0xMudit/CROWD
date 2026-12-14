import { useState } from 'react'
import { api, type Auction } from '../lib/api'
import { publicPractice } from '../lib/api'
const itemPath=(id:string)=>(publicPractice?'/item/':'/?auction=')+encodeURIComponent(id)

type Draft = {title:string, description:string, category:string}
type Fingerprint = { pixels:number[], color:string }
const colors: [string,number,number,number][] = [
  ['black',25,25,25],['white',235,235,235],['grey',135,135,135],['brown',128,75,40],
  ['blue',45,95,185],['red',200,44,44],['yellow',230,190,37],['green',54,147,65],
  ['purple',120,60,165],['orange',220,130,40],['pink',225,140,170],
]
export function fingerprint(bytes:Uint8ClampedArray):Fingerprint {
  if(bytes.length!==16*16*4)throw new Error('Invalid photo sample')
  const pixels:number[]=[]
  const histogram=new Map<string,number>()
  for(let i=0;i<bytes.length;i+=4){
    const [r,g,b]=bytes.slice(i,i+3)
    pixels.push(r,g,b)
    const nearest=colors.reduce((best,c)=>{
      const dist=([,x,y,z]:typeof c)=>(r-x)**2+(g-y)**2+(b-z)**2
      return dist(c)<dist(best)?c:best
    })[0]
    histogram.set(nearest,(histogram.get(nearest)??0)+1)
  }
  const color=[...histogram].sort((a,b)=>b[1]-a[1])[0][0]
  return {pixels,color}
}

export function distance(a:Fingerprint,b:Fingerprint) {
  return a.pixels.reduce((sum,n,i)=>sum+Math.abs(n-b.pixels[i]),0)/a.pixels.length
}

async function sample(url:string) {
  const src=new URL(url,window.location.origin)
  if(!url.startsWith('data:image/jpeg;base64,') && (src.origin!==window.location.origin || !/^\/(practice|v1\/media\/photos|v1\/community\/photos)\//.test(src.pathname)))throw new Error('Use an uploaded CROWD photo to create a draft.')
  const img=new Image()
  img.src=src.href
  await img.decode()
  const canvas=document.createElement('canvas')
  canvas.width=canvas.height=16
  const ctx=canvas.getContext('2d')
  if(!ctx)throw new Error('Photo sampling is unavailable.')
  ctx.drawImage(img,0,0,16,16)
  return fingerprint(ctx.getImageData(0,0,16,16).data)
}

const normalize=(value:string)=>value.trim().toLowerCase().replace(/\s+/g,' ')

export function PhotoDraft({cover,title,category,categories,busy,apply}:{
  cover:string,title:string,category:string,categories:string[],busy:boolean,apply:(d:Draft)=>void
}){
  const [draft,show]=useState<Draft>()
  const [matches,warn]=useState<Auction[]>([])
  const [notice,tell]=useState('')
  const [running,run]=useState(false)

  async function analyze(){
    run(true); show(undefined); warn([]); tell('Reading cover…')
    try{
      const photo=await sample(cover)
      const page=await api.auctions({page_size:24})
      const lots=page.items.filter(a=>a.status==='active'&&Date.parse(a.end_at)>Date.now())
      const similar:Auction[]=[]
      let checked=0
      let best:Auction|undefined
      let min=Infinity
      for(const a of lots){
        let delta=Infinity
        const src=a.image_urls[0]
        if(src)try{delta=distance(photo,await sample(src));checked++}catch{ /* Unsupported or unavailable reference. */ }
        if(delta<min){min=delta;best=a}
        if(delta<10 || (normalize(title).length>=5&&normalize(title)===normalize(a.title))) similar.push(a)
      }
      const picked=min<14&&best&&categories.includes(best.category)?best.category:category
      const item=title.trim()||(min<10&&best&&best.image_urls[0]?.startsWith('/practice/') ? best.title.split(' · ')[0] : picked.replaceAll('_',' ')+' item')
      const label=item[0].toUpperCase()+item.slice(1)
      show({category:picked,title:(title.trim()||label+' · '+photo.color+' tones').slice(0,110),
        description:label+'. The cover photo features '+photo.color+' tones. Please check the photos for details and ask about condition and included accessories before bidding.'})
      warn(similar)
      tell('Compared '+checked+' covers and '+lots.length+' titles. '+(min<14?'Similar cover found.':'Kept your category because the image match is uncertain.')+' Confirm the category, condition and description yourself.')
    }catch{tell('Could not compare this photo. Check your connection or use an uploaded cover and try again.')}
    finally{run(false)}
  }
  return <div className="draft-assist">
    <button type="button" disabled={busy||running} onClick={analyze}>{running?'Comparing…':'Suggest draft & check duplicates'}</button>
    <p role="status">{notice}</p>
    {matches.length>0&&<p>Similar cover or title. Review before publishing. {matches.map(m=>
      <a key={m.id} href={itemPath(m.id)} target="_blank" rel="noreferrer">{m.title} ↗ </a>)}</p>}
    {draft&&<div><strong>{draft.title} · {draft.category}</strong><p>{draft.description}</p>
      <button type="button" disabled={busy} onClick={()=>{apply(draft);show(undefined);tell('Applied. Edit the details before previewing.')}}>Use draft and replace description</button>
      <button type="button" onClick={()=>show(undefined)}>Dismiss</button></div>}
  </div>
}
