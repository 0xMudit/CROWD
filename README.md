<div align="center">

<img src="deploy/vercel/web/public/favicon.svg" alt="" width="64">

# CROWD · Two bids. One winner.

**Two buyers offer ₹2,000 for the same headphones. One loses the connection.**<br>
Did the bid count? Should they try again? Who actually leads?

CROWD is an auction marketplace for India built with React, React Native, FastAPI and PostgreSQL.

[**Try the live demo**](https://crowd-sand.vercel.app/) &nbsp; · &nbsp; [**Web & mobile tour**](https://crowd-sand.vercel.app/docs) &nbsp; · &nbsp; [**Interactive architecture**](https://crowd-sand.vercel.app/architecture) &nbsp; · &nbsp; [**Try the bid example**](https://crowd-sand.vercel.app/docs#engineering)

[![Backend checks](https://github.com/0xMudit/CROWD/actions/workflows/backend.yml/badge.svg?branch=main)](https://github.com/0xMudit/CROWD/actions/workflows/backend.yml)
[![Practice build](https://github.com/0xMudit/CROWD/actions/workflows/practice.yml/badge.svg?branch=main)](https://github.com/0xMudit/CROWD/actions/workflows/practice.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-5475cb)](LICENSE)

[![CROWD web marketplace with the bid walkthrough and live auction cards](docs/images/marketplace.jpg)](https://crowd-sand.vercel.app/)

</div>

## What problem does CROWD solve?

A bidder needs to know whether an offer counted, even on an unreliable connection. A seller needs a single, explainable result when the clock runs out. CROWD gives each accepted bid a receipt, rechecks competing offers against one price and separates the current leader from the final winner.

[See the decision sequence](docs/case-study.md#race-and-retry) · [Read the research Q&A](docs/research.md) · [Review a local load test](docs/performance-testing.md)

## What can I try in one minute?

Open the [marketplace](https://crowd-sand.vercel.app/). Choose **Try the demo** and pick a role. No email, wallet or payment details are required.

| Role | What to try |
| --- | --- |
| **Buyer** | Open a listing, inspect the bid history, visit the seller and place a practice bid. |
| **Seller** | Create an auction from a sample or upload your own photos. Share its link with a second browser profile and watch a buyer bid. |
| **Admin** | Inspect aggregate activity, recommendation experiments and unusual bidding patterns in the read-only dashboard. |

This is a public portfolio demo. Practice bids and listings use a shared database. Use fictional details and photos you can share publicly. No funds, tokens or goods change hands.

## What does it look like on web and mobile?

<table>
<tr><th width="58%">Web · Seller profile</th><th width="21%">Mobile · Explore</th><th width="21%">Mobile · Auction</th></tr>
<tr>
<td><a href="docs/images/seller.jpg"><img src="docs/images/seller.jpg" alt="Seller storefront, followers, reviews and listings" width="100%"></a></td>
<td><a href="docs/images/mobile-browse.jpg"><img src="docs/images/mobile-browse.jpg" alt="React Native auction discovery screen" width="100%"></a></td>
<td><a href="docs/images/mobile-auction.jpg"><img src="docs/images/mobile-auction.jpg" alt="React Native auction detail screen" width="100%"></a></td>
</tr>
</table>

Select any screenshot to enlarge it. The mobile images show the [React Native client](mobile/) rendered with [Expo for web](docs/images/README.md). Native distribution and device testing remain separate milestones.

## Did the ₹2,000 bid count?

Suppose Asha and Dev see the same minimum. Asha’s request locks the auction first. It commits, but the reply never reaches her phone.

| What happens next? | What CROWD returns | What it means |
| --- | --- | --- |
| Dev offers ₹2,000 | HTTP 409 with a new minimum of ₹2,100 | Dev decides whether to raise his offer. |
| Asha resends the same request and key | HTTP 201 with `replayed: true` | She gets the original receipt. There is still one bid. |
| Asha reuses that key for ₹2,200 | HTTP 409 for a changed request | A new offer requires a new key. |

Asha leads. She wins only if no higher eligible bid arrives and the reserve is met at closing. Try all three outcomes in the [interactive example](https://crowd-sand.vercel.app/docs#engineering) or inspect the [transaction](deploy/vercel/backend/crowd/services.py) and [concurrency tests](backend/tests/test_marketplace.py).

## What did we learn from research?

**Why extend a deadline?** [Roth and Ockenfels](https://www.cs.princeton.edu/courses/archive/spr04/cos444/papers/ockenfels_roth_2002.pdf) found more late bidding under eBay’s fixed close than under Amazon’s extension rule in the auctions they studied. CROWD gives competitors two more minutes after a qualifying late bid, with a default cap of three extensions. The best duration for this marketplace is still an open question.

**Why can a retry be safe?** [Stripe’s engineering article](https://stripe.com/blog/idempotency) explains how a request can succeed while the response disappears. CROWD stores the receipt alongside the accepted bid. The retry key identifies the buyer’s intent. The [row lock](https://www.postgresql.org/docs/17/explicit-locking.html#LOCKING-ROWS) handles different buyers competing for the same price.

**What does a click tell us?** [Hu, Koren and Volinsky](https://yifanhu.net/PUB/cf.pdf) describe uncertainty in preferences inferred from behavior. CROWD’s [session ranking](mobile/shared/discovery.ts) gives a save more weight than a view. Buyers can clear the signals.

**What could improve local discovery?** A buyer in Delhi might be closer to a seller in Noida than another seller across Delhi. [Uber’s H3 article](https://www.uber.com/in/en/blog/h3/) suggests an experiment with coarse pickup areas. Today the app filters by city. The [research notes](docs/research.md) explain how to test the idea before collecting any location data.

## What did we measure?

An [isolated local test](docs/performance-testing.md) ran 100 synthetic bidders over 10 auctions with up to 20 requests in flight. After 136 conflict retries, all 100 bids succeeded. Each leader and final price matched the highest bid.

The slowest buyers still waited too long. The 95th percentile time to acceptance was **43.93 seconds**, including queueing and retries during other builds. [The Tail at Scale](https://research.google/pubs/the-tail-at-scale/) explains why slow requests deserve attention. The next test should isolate queue time, lock wait and service time. This run establishes no public traffic capacity.

## How does the system fit together?

```mermaid
flowchart LR
    Web["React + TypeScript"] --> V["Vercel · Mumbai"]
    V --> P["FastAPI practice API"]
    P --> S[("Supabase PostgreSQL")]
    Mobile["React Native + Expo"] --> API["Local FastAPI"]
    Local["Local web client"] --> API
    API --> DB[("PostgreSQL 17")]
    Worker["Settlement worker"] --> DB
    DB --> Outbox["Transactional outbox"]
```

| Design choice | Why it matters | Explore |
| --- | --- | --- |
| Row locks per auction | Competing writes wait on the same listing. Popular listings can become bottlenecks. | [Concurrency](docs/case-study.md) |
| Request-driven settlement on Vercel | The demo avoids a continuously running worker. Quiet auctions may settle on the next visit. | [API entry point](deploy/vercel/api/index.py) |
| Separate local workers | Settlement and event delivery can run independently of web requests. | [Worker](backend/crowd/worker.py) · [Outbox](backend/crowd/outbox_publisher.py) |
| Optional personalization | Buyers control their history. Search and ranking can suggest items, while PostgreSQL determines the winner. | [Discovery](backend/crowd/discovery_api.py) · [Data ownership](docs/source-of-truth.md) |
| Seller guidance | Closing-price regression uses synthetic training data. Category and risk checks are advisory. | [Pricing](backend/crowd/pricing.py) · [Local scoring](backend/crowd/ml.py) |
| Public practice boundary | Wallet signatures authenticate accounts. Chat is participant-only and the admin demo is read-only. | [Wallet](deploy/vercel/backend/crowd/wallet.py) · [Community](deploy/vercel/backend/crowd/community.py) · [Storefront](deploy/vercel/backend/crowd/storefront.py) |

## How do I run it locally?

The [hosted edition](deploy/vercel/README.md) contains the portfolio UI, wallet login, chat and seller profiles. The **local stack** is designed for repeatable auctions, order simulations and backend testing.

For the local walkthrough, install Git, Docker Desktop and Node.js 24. In Windows PowerShell, run

```powershell
git clone https://github.com/0xMudit/CROWD.git
Set-Location CROWD
./beta.ps1
```

Open [localhost on port 8088](http://127.0.0.1:8088) and follow the [buyer and seller walkthrough](docs/local-beta.md). Stop with `./beta.ps1 -Stop`.

| Goal | Guide |
| --- | --- |
| Rebuild the live web application from source | [Vercel assembly and database setup](deploy/vercel/README.md) |
| Run the API, migrations and seeded data | [Development guide](docs/development.md) |
| Launch the Expo client | [Mobile setup](mobile/README.md) |
| Reproduce bid contention in isolation | [Load testing and results](docs/performance-testing.md) |
| Check what CI runs | [Backend](.github/workflows/backend.yml) · [Hosted build](.github/workflows/practice.yml) |

## What remains before a commercial launch?

CROWD demonstrates auctions and simulated fulfilment. Live payments, production logistics, signed mobile releases and high-traffic capacity validation remain outside the public demo. Follow the [issue tracker](https://github.com/0xMudit/CROWD/issues) for ongoing work.

Built by [Muditya Raghav](https://github.com/0xMudit). Contributions are welcome. Start with the [contributor guide](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md) and [security policy](SECURITY.md). Released under the [MIT license](LICENSE).
