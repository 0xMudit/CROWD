import type { Auction } from './api'

// A sparse feature space shared by listings and questions. No remote prompt or model service.
const groups = [
  'smartphone mobile phones phone मोबाइल फोन',
  'laptop laptops notebook लैपटॉप',
  'smartwatch smartwatches wearable fitness',
  'speaker speakers स्पीकर',
  'sofa couch सोफा', 'dumbbell dumbbells weights', 'sunglasses shades चश्मा',
  'tablet tablets टैबलेट', 'jacket jackets जैकेट',
  'watch watches wristwatch timepiece ghadi ghadiyan घड़ी घडी घड़ियाँ',
  'headphones headphone earphones headset earbuds audio pods हेडफोन ईयरफोन',
  'shoes shoe sneakers trainers footwear jute joote जूते',
  'bicycle bike cycling cycle साइकिल',
  'camera photography dslr कैमरा',
  'lamp light lighting दीपक लैंप',
  'chair seating recliner kursi कुर्सी',
  'vinyl record records lp',
  'bag purse handbag बैग',
  'guitar guitars गिटार',
  'basketball बास्केटबॉल',
  'cricket क्रिकेट',
  'wall painting artwork poster पेंटिंग',
  'picture frame photo तस्वीर',
  'dinner dinnerware dishes plates बर्तन',
  'vintage old antique retro purana purani पुरानी पुराना',
  'electronics electronic gadgets इलेक्ट्रॉनिक्स',
  'running jogging दौड़ने',
  'wireless bluetooth ताररहित',
  'red laal लाल','blue neela नीला','black kaala काला',
]
const words = (s:string) => s.normalize('NFC').toLowerCase().match(/[\p{L}\p{M}\p{N}]+/gu) ?? []
const dimension = new Map<string,string>()
for (const group of groups) {
  const tokens = words(group)
  if (tokens[0]) for (const token of tokens) dimension.set(token,tokens[0])
}
const stop = new Set(words('a an the find show looking for me i want to buy only in under below up to less than max rs rupees within budget please something cheaper cheapest options instead and or of city near now need get do you have what about mujhe dikhaye dikhao chahiye wala wali ke se kam tak ki ka mein me aur sirf mujhe koi kharidna hai hain मुझे तक में से कम की के का दिखाओ चाहिए रुपये सिर्फ और वाली वाला कोई'))
const cities: Record<string,string> = {bangalore:'bengaluru',bombay:'mumbai',dilli:'delhi','दिल्ली':'delhi','मुंबई':'mumbai','पुणे':'pune','चेन्नई':'chennai','बेंगलुरु':'bengaluru','जयपुर':'jaipur','कोलकाता':'kolkata','हैदराबाद':'hyderabad'}
const tokens = (s:string) => [...new Set(words(s).filter(t=>!stop.has(t)).map(t=>dimension.get(t) ?? t))]
export type Intent = { terms:string[], city?:string, max?:number, cheap?:boolean }
export const empty:Intent = {terms:[]}

export function interpret(input:string, items:Auction[], previous:Intent=empty):Intent {
  let text=input.toLowerCase().replaceAll(',','').replace(/[०-९]/g,x=>String(x.charCodeAt(0)-2406))
  let max=previous.max
  const price=/(?:₹|under|less than|below|upto|up to|max|budget|within|rs\.?)\s*(?:₹|rs\.?)?\s*(\d{1,8})(k)?\b|(\d{1,8})(k)?\s*(?:rupees|rs|ke andar|se kam|tak|रुपये|तक|से कम)|^\s*(\d{1,8})(k)?\s*$/i
  text=text.replace(price,(_,a,k,b,l,c,m)=>{max=Number(a||b||c)*(k||l||m?100000:100);return ' '})
  if (/any price|no limit/.test(text)){max=undefined;text=text.replace(/any price|no limit/,' ')}
  const locations=new Set([...Object.values(cities),...items.map(a=>a.city.toLowerCase())])
  let city=previous.city
  if (/anywhere|all cities/.test(text)){city=undefined;text=text.replace(/anywhere|all cities/,' ')}
  for (const place of [...locations].sort((a,b)=>b.length-a.length)) {
    if(place.includes(' ') && text.includes(place)){city=place;text=text.replace(place,' ');break}
  }
  const terms=tokens(words(text).filter(w=>{
    const place=cities[w]??w
    if(!locations.has(place))return true
    city=place
    return false
  }).join(' '))
  const modifier = terms.length && terms.every(t=>['vintage','red','blue','black','running','wireless'].includes(t))
  return {city,max,terms:terms.length ? modifier?[...new Set([...previous.terms,...terms])]:terms :previous.terms,
    cheap:/cheap|sasta|सस्ता/.test(input.toLowerCase())||previous.cheap}
}

export const priceOf=(a:Auction)=>a.current_bid_paise ?? a.starting_price_paise
export const rupees=(n:number)=>'₹'+(n/100).toLocaleString('en-IN',{maximumFractionDigits:2})
export const active=(a:Auction,now:number)=>a.status==='active'&&Date.parse(a.end_at)>now&&Date.parse(a.start_at)<=now

export function rank(items:Auction[],intent:Intent,now=Date.now()) {
  const docs=items.filter(a=>active(a,now)).map(a=>{
    const features=new Map<string,number>()
    for(const [text,weight] of [[a.title,4],[a.category,2],[a.description.slice(0,350),1]] as const){
      for(const t of tokens(text)) if(!features.has(t))features.set(t,weight)
    }
    return {a,features}
  })
  const counts=new Map<string,number>()
  for(const {features} of docs)for(const t of features.keys()) counts.set(t,(counts.get(t)??0)+1)
  const idf=(t:string)=>1+Math.log((1+docs.length)/(1+(counts.get(t)??0)))
  const norm=Math.hypot(...intent.terms.map(idf))
  return docs.flatMap(({a,features})=>{
    if(intent.city&&a.city.toLowerCase()!==intent.city || intent.max!==undefined&&priceOf(a)>intent.max)return []
    const matched=intent.terms.filter(t=>features.has(t))
    if(intent.terms.length&&!matched.length)return []
    const length=Math.hypot(...[...features].map(([t,w])=>w*idf(t)))
    const score=norm&&length ? matched.reduce((sum,t)=>sum+idf(t)**2*features.get(t)!,0)/(length*norm) : 0
    return [{a,matched,score}]
  }).sort((x,y)=>intent.cheap?priceOf(x.a)-priceOf(y.a):y.score-x.score||priceOf(x.a)-priceOf(y.a))
}
