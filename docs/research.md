# Did my bid go through?

Asha offers ₹2,000 for a pair of headphones. The network drops. Dev taps the same price a moment later and gets a message that the minimum has gone up. Asha sees a spinner.

Dev has accidentally learned something Asha still needs to know. **Her bid counted.** How can the app give each person a useful answer without recording a second bid?

[Try the three requests](https://crowd-sand.vercel.app/docs#engineering) · [Inspect the sequence diagram](case-study.md#race-and-retry) · [Read the code](../deploy/vercel/backend/crowd/services.py)

This is a worked example. The measurements later in this article come from a separate local test.

[![Practice auction · Two buyers offer the same amount for headphones. Open the five-part example.](images/bidding-guide.jpg)](https://crowd-sand.vercel.app/docs)

## 1. Which question does a receipt answer?

A receipt tells Asha that one particular offer was accepted. It cannot promise that she still leads. A higher offer might have arrived between the commit and her retry.

[Stripe’s account of API failures](https://stripe.com/blog/idempotency) describes the ambiguous case where a server finishes work but its response disappears. [The AWS Builders’ Library](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/) explains why a caller-provided identifier helps distinguish a retry from a different request. For CROWD, both the identity of the buyer and the contents of the offer matter.

| Request on the same auction | Server decision | What the buyer should do |
| --- | --- | --- |
| Asha submits 200,000 paise with key A | Record one valid bid and its response | Keep the same key if delivery is uncertain |
| Dev submits 200,000 paise with key D | Reject the stale price and return `X-Minimum-Bid-Paise: 210000` | Decide whether to offer more |
| Asha repeats 200,000 paise with key A | Return the stored response with `replayed: true` | Refresh the listing to see the current leader |
| Asha changes to 220,000 paise with key A | Reject the changed request | Confirm the new offer with a new key |

The [API handler](../deploy/vercel/backend/crowd/main.py) skips recording a second behavioral signal on replay. That matters even in a demo. Counting a network retry as fresh enthusiasm would distort personalization.

## 2. Why use two locks?

A duplicate request and a competing bid are different races. An advisory transaction lock groups attempts with the same buyer and retry key. A row lock serializes competing changes to an auction. [PostgreSQL’s locking guide](https://www.postgresql.org/docs/17/explicit-locking.html#LOCKING-ROWS) explains why a competing writer waits for the transaction holding the row.

The [bid service](../deploy/vercel/backend/crowd/services.py) takes the locks, checks for a stored response, then checks eligibility, deadline and minimum for a new offer. Asha’s phone clock and Dev’s cached screen cannot decide the outcome. The database can tell us which transaction acquired the lock. It cannot tell us who tapped first.

**How could this fail?** A single popular listing can attract a long queue. Holding a lock while waiting for an external service would make that worse. Delivery work belongs outside the bid transaction. The [local outbox publisher](../backend/crowd/outbox_publisher.py) reads committed events separately.

**What should we test?** In [the marketplace tests](../backend/tests/test_marketplace.py), find `test_bid_row_lock_allows_only_one_concurrent_minimum_bid`. Both buyers offer the same minimum. Only one can succeed at that price. A separate retry test covers a lost reply and changed input.

## 3. Is an auction more useful if the clock can move?

Roth and Ockenfels compared bidding near closing time on eBay and Amazon. In those second-price auctions, more bidding happened late under eBay’s fixed close. Read the [2002 paper](https://www.cs.princeton.edu/courses/archive/spr04/cos444/papers/ockenfels_roth_2002.pdf) hosted by Princeton.

CROWD uses visible ascending offers. Its rule is a design choice for that format. A bid accepted in the last 120 seconds adds 120 seconds to the existing deadline. By default the auction allows three extensions.

| Event | New close | Remaining extensions |
| --- | --- | --- |
| Original listing | 6:00 pm | 3 |
| Accepted bid at 5:59 pm | 6:02 pm | 2 |
| Retry of the same accepted bid | 6:02 pm | 2 |
| Accepted bid at 6:01 pm | 6:04 pm | 1 |

A server replay returns before the extension logic. A winning bid must still meet any reserve. A lot without a qualifying bid can close without creating an order.

**What would change our mind?** Compare fixed and extended deadlines in a controlled practice experiment. Measure how often another distinct bidder responds after a late offer, time added per auction and the fraction of buyers who leave before closing. The research does not establish an ideal extension for CROWD.

## 4. What can a view teach a recommender?

A buyer can open a camera listing because they want the lens, dislike the price or simply like the photo. [Hu, Koren and Volinsky](https://yifanhu.net/PUB/cf.pdf) discuss the different levels of confidence attached to implicit feedback.

CROWD uses a simpler, inspectable [session scorer](../mobile/shared/discovery.ts). A view has weight 0.32, a save 1 and a bid 1.5. A repeated view of an already visited item is ignored by the view rule. These weights are heuristics. The paper describes a different factorization model. Closing-price regression is a separate seller tool trained on synthetic examples.

**What would we measure?** Compare the ranked feed with a time-ordered feed for consenting sessions. Count distinct listings saved or bid on per impression and track category diversity. A viewer cannot choose a listing the algorithm never shows. Keep a way to opt out and reset history. The [source-of-truth guide](source-of-truth.md) explains where model influence ends.

## 5. What can a ride-sharing map teach a marketplace?

Suppose a buyer in Delhi would collect a bicycle across the border in Noida. A city filter can omit that seller while including a long trip across Delhi.

[Uber Engineering’s H3 article](https://www.uber.com/in/en/blog/h3/) describes grouping geographic events into cells at multiple resolutions. For an auction marketplace, the useful idea is to find candidate listings near a buyer without scanning every listing. **CROWD currently uses city search.** Here is a proposed experiment.

1. Generate synthetic pickup points near a city boundary, including points on opposite sides of a river.
2. Compare the city filter with a coarse H3 cell plus its neighbors. Calculate exact distances on the synthetic set to identify nearby items missed by either method.
3. Measure recall within a chosen radius, empty searches and query latency. Inspect boundary failures. Two neighboring cells may have poor transport links.
4. Only consider real pickup areas if the experiment helps. Let the seller choose a broad area, avoid publishing precise coordinates and keep the city filter available.

No location permissions or H3 dependency are needed to use the [current search](../deploy/vercel/backend/crowd/find.py).

## 6. What did the load test actually prove?

In the [local run](performance-testing.md), every one of 10 auctions ended the test with the correct leader and highest accepted price. The runner achieved that result with 100 synthetic bidders, a concurrency limit of 20 and 136 conflict retries. The runner automatically raises its synthetic offer to the new minimum. A real buyer must decide whether to do that.

The first attempt hit HTTP 429 because all buyers shared an IP. We raised only the isolated test limit and reduced concurrency for the successful run. Changing two variables makes this unsuitable for comparing throughput.

The 95th percentile was **43.93 seconds**. The [runner](../backend/perf/run_auction_load.py) starts timing before a client enters the concurrency gate. It measures waiting and retry time as well as network and API work. Other builds were running on the same machine. We cannot attribute the delay to row locks alone.

[Dean and Barroso’s paper on tail latency](https://research.google/pubs/the-tail-at-scale/) motivates measuring the people who wait longest. On an idle host, repeat the same workload with one auction and then ten. Hold the rate limit, worker count and number of requests constant. Log queue time, request latency, lock wait and retries separately. A service-level target needs those measurements and a representative environment.

## What is ready to demonstrate?

The [public project](https://crowd-sand.vercel.app/) demonstrates discovery, bidding, listings, seller reputation and conversations with practice accounts. The [local walkthrough](case-study.md#eight-minute-demonstration) also exercises simulated order fulfilment. Designed experiments above remain future work. There is no claim of commercial readiness, live payment processing or validated 10,000-user capacity.
