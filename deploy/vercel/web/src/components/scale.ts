export const scenarios = [
  { name: 'Catalog rush', reads: 98, hit: 95, hot: 10 },
  { name: 'Final minute', reads: 85, hit: 90, hot: 80 },
  { name: 'Cold cache', reads: 98, hit: 0, hot: 10 },
]

// A snapshot of outstanding requests. Hit share applies only to public reads.
export function splitLoad(total: number, reads: number, hit: number, hot: number) {
  const catalog = Math.round(total * reads / 100)
  const edge = Math.round(catalog * hit / 100)
  const bids = total - catalog
  const busy = Math.round(bids * hot / 100)
  return { edge, misses: catalog - edge, bids, busy, origin: total - edge }
}

export const failures = [
  ['Two buyers tie', 'Who takes the lead?',
    'PostgreSQL locks the listing before the API checks its minimum. When the first valid offer commits, the other buyer sees a conflict and can choose a higher price.',
    'Route each auction to one write partition. Limit its queue and reject overload early. Extra partitions help independent listings. One listing still needs an ordered decision.',
    'services.py#L84'],
  ['A reply disappears', 'What if a phone retries?',
    'The bid and receipt commit together. The same buyer, key and payload recover the receipt. Reusing the key for a changed offer returns a conflict.',
    'Cap retries and add randomized delays for transient failures. Keep keys with the bid owner across failover. Never raise a buyer’s price automatically.',
    'services.py#L96'],
  ['A listing goes viral', 'Can we cache a price?',
    'Catalog pages contain up to 100 items. The listing ID breaks sort ties. The bidding service checks the current row even when the screen shows an older price.',
    'Cache public summaries briefly and combine simultaneous refreshes. Keep sessions, messages and bids out of shared caches. Test stale prices and cold starts.',
    'main.py'],
  ['Time runs out', 'Can two workers create two orders?',
    'A valid bid in the last 120 seconds extends the deadline by 120 seconds up to the listing limit. Closing skips locked rows. A unique auction key prevents a second order.',
    'Replace request-triggered batches with scheduled workers. Monitor the oldest overdue listing and test crashes during settlement.',
    'models.py#L213'],
  ['Alerts stall', 'Can a notification delay a bid?',
    'The transaction records an outbox event with the bid. The public demo disables the background publisher. A stored event alone cannot confirm delivery.',
    'Run independent consumers, deduplicate by event and recipient, isolate repeated failures and measure the age of the oldest unsent event.',
    'services.py#L159'],
  ['Search gets slow', 'What can we drop first?',
    'Photo search checks up to 100 live candidates. This bounds work per search but can miss a match outside the sample.',
    'Index image features offline and reserve database capacity for bids. Under overload, disable photo matching and personalized picks before rejecting bids.',
    'find.py'],
] as const
