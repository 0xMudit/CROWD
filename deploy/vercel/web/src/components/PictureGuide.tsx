import { useState } from 'react'
import { ArrowLeft, ArrowRight, RotateCcw } from 'lucide-react'
import './picture-guide.css'

const art = {
  pair: ['bids', 0, 'Asha and Dev with their phones and yellow headphones.', '01 / The offer', 'Two buyers. One price.'],
  offline: ['bids', 1, 'Asha looks worried as she checks her phone.', '02 / Signal lost', 'Did the bid count?'],
  receipt: ['bids', 2, 'Asha smiles as she reads the confirmation.', '03 / Retry', 'One bid. One receipt.'],
  raise: ['bids', 3, 'Dev looks at the new minimum on his phone.', '04 / The choice', 'Raise to ₹2,100 or pass?'],
  browse: ['market', 0, 'A shopper examines a vintage camera.', 'Discover', 'Find your next favourite.'],
  sell: ['market', 1, 'A seller photographs a red high-top sneaker.', 'Seller studio', 'Show every detail.'],
  chat: ['market', 2, 'Two people reading a message on a phone.', 'Chat', 'Ask before you bid.'],
  finish: ['market', 3, 'Asha celebrates in yellow headphones.', '05 / Closing time', 'The winning bid is ₹2,000.'],
} as const

const story = [
  ['pair', 'Did my bid go through?', 'Asha and Dev both want the same headphones. Bidding starts at ₹2,000. They each tap “Place bid” for that amount.', 'Who gets the lead?'],
  ['offline', 'Asha loses her signal', 'CROWD saves Asha’s ₹2,000 bid first. Her phone goes offline before the reply arrives. She sees a spinner, but her bid already counts.', 'Should she try again?'],
  ['receipt', 'One tap, one receipt', 'When Asha reconnects, the app can send the same request again. CROWD recognizes its reference number and returns the original receipt. There’s still just one bid.', 'What about Dev?'],
  ['raise', 'Dev sees a new price', 'Dev’s ₹2,000 offer is too low now. The next bid must be at least ₹2,100. He can raise his offer or walk away. CROWD never raises it for him.', 'Who wins?'],
  ['finish', 'Asha wins this round', 'Dev passes. No one bids higher, and the seller’s minimum is met. When time runs out, Asha gets a practice order. No payment or shipping is involved.', 'Read again'],
] as const

const guides = [
  ['browse', 'Search & save', 'Find a listing', 'search'],
  ['sell', 'Selling', 'List an item', 'selling'],
  ['chat', 'Messages', 'Chat with a seller', 'messages'],
  ['finish', 'Bidding', 'Check who won', 'orders'],
] as const

const pictures: Record<string, keyof typeof art> = {
  search:'browse', bidding:'raise', messages:'chat', selling:'sell', profiles:'sell',
  orders:'finish', account:'pair', safety:'receipt', learning:'browse', faq:'offline',
}

function Scene({ name, caption = false, topic }: { name: keyof typeof art, caption?: boolean, topic?: string }) {
  const [sheet, position, alt, label, headline] = art[name]
  const context = topic ? topicLabels[topic] : undefined
  return <div className="guide-scene" data-scene={position}>
    <img src={'/guide/' + sheet + '.webp'} alt={alt} width="1254" height="1254"/>
    {(caption || context) && <div className="scene-label"><small>{context?.[0] ?? label}</small><strong>{context?.[1] ?? headline}</strong></div>}
  </div>
}

const topicLabels: Record<string, [string,string]> = {
  search: ['Discovery', 'Find your next favourite.'],
  selling: ['Seller studio', 'Show every detail.'],
  bidding: ['Bidding', 'Set your limit.'],
  messages: ['Chat', 'Ask before you bid.'],
  profiles: ['Seller profile', 'Check the reviews.'],
  orders: ['Practice win', 'See the final price.'],
  account: ['Your account', 'Pick a role to try.'],
  safety: ['Privacy', 'Keep access keys private.'],
  learning: ['Recommendations', 'You control your picks.'],
  faq: ['Connection lost?', 'Check My bids first.'],
}

export function TopicPicture({ topic }: { topic: string }) {
  const name = pictures[topic]
  return name ? <Scene name={name} topic={topic}/> : null
}

export function PictureStory() {
  const [page, go] = useState(0)
  const [answer, respond] = useState<boolean>()
  const [picture, title, body, next] = story[page]
  const last = page === story.length - 1
  return <>
    <div className="story">
      <Scene name={picture} caption/>
      <div className="story-copy">
        <div aria-live="polite" aria-atomic="true">
          <small>Practice auction · {page + 1} of {story.length}</small>
          <h1>{title}</h1>
          <p>{body}</p>
        </div>
        <div className="story-progress" aria-label="Story pages" role="group">
          {story.map(([, name], i) => <button key={name} aria-label={'Page ' + (i+1) + ', ' + name}
            aria-pressed={i === page} onClick={() => go(i)}/>)}
        </div>
        <div className="story-controls">
          <button disabled={!page} aria-label="Previous page" onClick={() => go(page-1)}><ArrowLeft size={17}/></button>
          <button onClick={() => { if (last) respond(undefined); go(last ? 0 : page+1) }}>{next}{last ? <RotateCcw size={16}/> : <ArrowRight size={16}/>}</button>
        </div>
      </div>
    </div>
    {last && <div className="story-quiz">
      <h2>Quick check</h2>
      <p>How many bids did CROWD record when Asha retried the same request?</p>
      <div><button aria-pressed={answer === true} onClick={() => respond(true)}>One bid</button>
        <button aria-pressed={answer === false} onClick={() => respond(false)}>Two bids</button></div>
      <p role="status">{answer === true ? 'Exactly! The same request gets the same receipt.' :
        answer === false ? 'Look at Asha’s receipt again. A retry only asks for the result of the first bid.' : ''}</p>
    </div>}
    <div className="story-links">
      <a href="#results">Test results <ArrowRight size={16}/></a>
      <a href="#engineering">Try the bid example <ArrowRight size={16}/></a>
      <a href="/">Browse auctions <ArrowRight size={16}/></a>
    </div>
    <div className="picture-guides">
      <h2>What would you like to do?</h2>
      <div>{guides.map(([name, caption, label, hash]) =>
        <a key={name} href={'#'+hash}>
          <Scene name={name}/>
          <span><small>{caption}</small><strong>{label} <ArrowRight size={15}/></strong></span>
        </a>
      )}</div>
    </div>
  </>
}
