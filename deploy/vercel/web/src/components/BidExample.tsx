import { useState } from 'react'

const examples = [
  ['Dev bids ₹2,000', '409 · Minimum changed', 'The next minimum is ₹2,100. Dev decides whether to raise his offer.'],
  ['Asha retries ₹2,000', '201 · Receipt replayed', 'The buyer, item, amount and key match. Asha gets her original receipt.'],
  ['Asha edits the amount', '409 · Key already used', 'The original key belongs to the ₹2,000 offer. Asha needs a new key to bid ₹2,200.'],
] as const

export default function BidExample() {
  const [selected, change] = useState(0)
  const [, status, message] = examples[selected]
  return <div className="bid-example">
    <small>Worked example · No live bids</small>
    <h2>One bid is on the books. What happens next?</h2>
    <p>Asha’s ₹2,000 offer was accepted, but her phone lost the reply. Dev still sees the old minimum. Choose a request to see the result.</p>
    <div className="case-options" role="group" aria-label="Example request">
      {examples.map(([label], i) => <button key={label} aria-pressed={selected === i} onClick={() => change(i)}>{label}</button>)}
    </div>
    <div className="case-answer" aria-live="polite" aria-atomic="true">
      <strong>{status}</strong><p>{message}</p>
      <span>Recorded bids · 1 &nbsp; / &nbsp; Leader · Asha &nbsp; / &nbsp; Price · ₹2,000</span>
    </div>
  </div>
}
