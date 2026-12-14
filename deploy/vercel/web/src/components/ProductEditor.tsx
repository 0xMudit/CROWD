import { PhotoDraft } from './PhotoDraft'
import {useState} from 'react'
import {Camera, X} from 'lucide-react'
import {Input} from './ui/input'
import {NativeSelect} from './ui/native-select'

export const blankProduct={title:'',city:'',description:'',category:'electronics',photos:[] as string[]}
type Product=typeof blankProduct

async function resize(file:File){
 if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>8000000)throw Error('Choose a JPEG, PNG or WebP up to 8 MB.')
 const bmp=await createImageBitmap(file)
 try{
  if(bmp.width*bmp.height>32000000)throw Error('Choose a photo under 32 megapixels.')
  for (const side of [1280,960,720]){
   const ratio=Math.min(1,side/Math.max(bmp.width,bmp.height))
   const canvas=document.createElement('canvas')
   canvas.width=Math.round(bmp.width*ratio)
   canvas.height=Math.round(bmp.height*ratio)
   if(Math.min(canvas.width,canvas.height)<80)throw Error('Choose a larger photo, at least 80 pixels on both sides.')
   const context=canvas.getContext('2d')
   if(!context)throw Error('Could not process photo.')
   context.fillStyle='#fff'
   context.fillRect(0,0,canvas.width,canvas.height)
   context.drawImage(bmp,0,0,canvas.width,canvas.height)
   const value=canvas.toDataURL('image/jpeg',0.82)
   if(value.length<=720000)return value
  }
  throw Error('Image too complex. Choose a smaller photo.')
 }finally{bmp.close()}
}

export function ProductEditor({value,change,categories,busy,setBusy}:{value:Product;change:(next:Product)=>void;categories:string[];busy:boolean;setBusy:(state:boolean)=>void}){
 const [error,fail]=useState('')
 async function add(files:File[]){
   fail('')
   if(!files.length)return
   if(files.length+value.photos.length>3){fail('Choose up to three photos in total.');return}
   setBusy(true)
   try{
    const photos=[...value.photos]
    for(const f of files)photos.push(await resize(f))
    change({...value,photos})
   }catch(e){fail(e instanceof Error&&e.name==='Error'?e.message:'Could not read this photo. Please try another.')}
   finally{setBusy(false)}
 }
 return <fieldset className="product-editor" disabled={busy}>
 <label>Product title<Input maxLength={100} value={value.title} placeholder="e.g. Yamaha acoustic guitar" onChange={e=>change({...value,title:e.target.value})}/></label>
 <div><label>Category<NativeSelect value={value.category} onChange={e=>change({...value,category:e.target.value})}>{categories.map(c=><option key={c} value={c}>{c[0].toUpperCase()+c.slice(1)}</option>)}</NativeSelect></label>
 <label>City<Input placeholder="e.g. Pune" value={value.city} maxLength={60} onChange={e=>change({...value,city:e.target.value})}/></label></div>
 <label>Description<textarea rows={4} placeholder="Describe the item, what’s included and any defects." maxLength={1500} value={value.description} onChange={e=>change({...value,description:e.target.value})}/></label>
 <label className="upload-box"><Camera/>{busy?'Preparing photos…':'Add product photos'}<small>1–3 photos · JPEG, PNG or WebP · 8 MB each</small>
 <input type="file" aria-label="Add product photos" multiple accept="image/jpeg,image/png,image/webp" onChange={e=>{void add(Array.from(e.target.files||[]));e.target.value=''}}/></label>
 {error&&<p role="alert">{error}</p>}
 <div className="photo-order">{value.photos.map((src,i)=><figure key={i}><img src={src} alt={'Product photo '+(i+1)}/>
 <button type="button" aria-label={'Remove photo '+(i+1)} onClick={()=>change({...value,photos:value.photos.filter((_,n)=>n!==i)})}><X size={17}/></button>
 {i===0?<small>Cover</small>:<button type="button" onClick={()=>change({...value,photos:[src,...value.photos.filter((_,n)=>n!==i)]})}>Set cover</button>}</figure>)}</div>
 {value.photos[0]&&<PhotoDraft key={JSON.stringify([value.photos[0],value.title,value.category])}
   cover={value.photos[0]} title={value.title} category={value.category} categories={categories} busy={busy}
   apply={draft=>change({...value,...draft})}/>}
 <small>Use photos you own. Photos are public and remain stored after cancellation. Leave out personal details, links and payment information.</small>
 </fieldset>
}
