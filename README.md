[![CROWD — Two bids. One winner. Asha and Dev compete for yellow headphones.](docs/images/crowd-banner.webp)](https://crowd-sand.vercel.app/)

<div align="center">

<h1>CROWD · Real-time auctions</h1>

**Run a practice auction and see how FastAPI and PostgreSQL handle competing bids, duplicate requests and live updates.**

[Marketplace tests](backend/tests/test_marketplace.py) · [Performance notes](docs/performance-testing.md)

[**Try CROWD**](https://crowd-sand.vercel.app/) &nbsp; · &nbsp; [**Shopping assistant**](https://crowd-sand.vercel.app/ml-lab) &nbsp; · &nbsp; [**Photo walkthrough**](https://crowd-sand.vercel.app/docs) &nbsp; · &nbsp; [**System architecture**](https://crowd-sand.vercel.app/architecture) &nbsp; · &nbsp; [**1M design target**](https://crowd-sand.vercel.app/architecture#scale) &nbsp; · &nbsp; [**Test dashboard**](https://crowd-sand.vercel.app/docs#results)

### See the product in 12 seconds

[![Animated CROWD product tour showing seller storefront, mobile auction discovery, an auction detail page, and the buyer journey. Screenshots from the practice app; no real payments or goods.](docs/images/crowd-demo.gif)](https://crowd-sand.vercel.app/)

*A looping screenshot tour of the web and Expo clients. [Open the live practice beta](https://crowd-sand.vercel.app/) to try the flows yourself.*

[![Backend checks](https://github.com/0xMudit/CROWD/actions/workflows/backend.yml/badge.svg?branch=main)](https://github.com/0xMudit/CROWD/actions/workflows/backend.yml)
[![Practice build](https://github.com/0xMudit/CROWD/actions/workflows/practice.yml/badge.svg?branch=main)](https://github.com/0xMudit/CROWD/actions/workflows/practice.yml)
[![Mobile client checks](https://github.com/0xMudit/CROWD/actions/workflows/mobile.yml/badge.svg?branch=main)](https://github.com/0xMudit/CROWD/actions/workflows/mobile.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-5475cb)](LICENSE)

</div>

## Did my bid count when my phone went offline?

Asha and Dev both offer **₹2,000** for one pair of headphones. CROWD records Asha’s bid first, but her phone goes offline before she sees the receipt. Should she tap again?

<table>
<tr>
<td width="25%"><img src="docs/images/offer-2.jpg" width="100%" alt="Asha loses the reply"><br><b>Lost connection</b><br>Her offer is already on record.</td>
<td width="25%"><img src="docs/images/offer-3.jpg" width="100%" alt="Asha receives confirmation"><br><b>Safe retry</b><br>The same request returns one receipt.</td>
<td width="25%"><img src="docs/images/offer-4.jpg" width="100%" alt="Dev considers raising the price"><br><b>New minimum</b><br>Dev can bid ₹2,100 or walk away.</td>
<td width="25%"><img src="docs/images/offer-5.jpg" width="100%" alt="Asha celebrates a practice win"><br><b>Closing time</b><br>Dev passes. Asha wins at ₹2,000.</td>
</tr>
</table>

**What this demonstrates** · A buyer can recover a receipt after a network failure. The seller gets a single result even when offers arrive together. [Try the three possible requests](https://crowd-sand.vercel.app/docs#engineering) or [see the complete photo story](https://crowd-sand.vercel.app/docs).

## What can I try in one minute?

[Ask CROWD](https://crowd-sand.vercel.app/ml-lab) for “मुंबई में घड़ी”, then try “under ₹5,000”. The browser ranks up to 100 live listings using weighted concept vectors and cosine similarity. The vocabulary is curated and follow-ups stay in memory. [Follow all six phases](https://github.com/0xMudit/CROWD/issues/81).

Open the [marketplace](https://crowd-sand.vercel.app/) and choose **Try the demo**. No email, wallet or payment details required.

[![Four ways to explore CROWD. Find a listing, publish an item, ask the seller a question and check the winner.](docs/images/market-guide.jpg)](https://crowd-sand.vercel.app/docs)

| Choose a role | Try it | What to look for |
| --- | --- | --- |
| **Buyer** | Search, open an item and bid | Seller reviews, saved items, private chat and the next valid bid |
| **Seller** | Upload photos or start with a sample | Listing preview, pricing guidance and a shareable storefront |
| **Admin** | Open the read-only dashboard | Recommendation experiments, model errors and unusual activity |

Practice accounts share a database. Use fictional details and photos you can share publicly. No money or goods change hands. The campaign features fictional, AI-generated adult models.

## How does it look on web and mobile?

[![Auction catalog with category navigation, filters, close times and current prices. Open the live practice marketplace to bid.](docs/images/auction-listings.jpg)](https://crowd-sand.vercel.app/)

<table>
<tr><th width="58%">Web · Check a seller’s reputation</th><th width="21%">Mobile · Discover</th><th width="21%">Mobile · Inspect a bid</th></tr>
<tr>
<td><a href="docs/images/seller.jpg"><img src="docs/images/seller.jpg" alt="Seller storefront, followers, reviews and listings" width="100%"></a></td>
<td><a href="docs/images/mobile-browse.jpg"><img src="docs/images/mobile-browse.jpg" alt="React Native auction discovery screen" width="100%"></a></td>
<td><a href="docs/images/mobile-auction.jpg"><img src="docs/images/mobile-auction.jpg" alt="React Native auction detail screen" width="100%"></a></td>
</tr>
</table>

The [mobile client](mobile/) uses React Native. These [Expo web captures](docs/images/README.md) show its screens. Native distribution and device testing remain separate milestones.

The mobile workflow runs TypeScript and ESLint checks on each mobile change. It does not build a signed app or replace Android/iOS device testing.

## How does CROWD work?

[![System architecture. The hosted React app calls FastAPI on Vercel and PostgreSQL on Supabase. The local web and Expo clients connect to a separate API and database.](docs/diagrams/architecture.svg)](https://crowd-sand.vercel.app/architecture)

**Hosted demo** · The web client displays prices and deadlines. FastAPI checks permissions. PostgreSQL records the accepted bid, its receipt and the latest leader together. Catalog and order requests trigger settlement, so a quiet auction can take longer to produce an order.

**Local development** · A separate database lets contributors run repeatable tests. Workers can close auctions and publish committed events independently. See the [architecture case study](docs/case-study.md) and [interactive system map](https://crowd-sand.vercel.app/architecture).

### How do two taps become one recorded offer?

[![Bid decision tree. An identical retry returns the first receipt. A stale price or reusing an accepted key for a new amount returns a conflict.](docs/diagrams/bid-flow.svg)](https://crowd-sand.vercel.app/docs#engineering)

A **retry key** identifies the original request. A **row lock** makes competing buyers take turns updating that listing. CROWD checks the latest minimum while holding the lock and stores exact amounts in integer paise. A receipt confirms an accepted bid. The deadline and reserve decide whether the leader wins.

[Bid transaction](deploy/vercel/backend/crowd/services.py) · [Concurrency tests](backend/tests/test_marketplace.py) · [Sequence diagram](docs/case-study.md#race-and-retry)

## What would a million concurrent requests mean?

[Try the interactive traffic model](https://crowd-sand.vercel.app/architecture#scale) or [read the validation plan](https://crowd-sand.vercel.app/docs#scale). **One million is an unverified design target.** The largest recorded local test allowed 50 simultaneous requests.

In the default scenario, 98% of one million outstanding requests are public reads. If a proposed edge cache serves 95% of those reads, 49,000 read misses and 20,000 bid attempts still reach the API. Switch to **Final minute** to see why adding more servers cannot remove contention on a single auction row.

## What did we verify?

[![114 passing tests across three GitHub Actions runs on 14 December 2026. Backend 76, web client 32 and practice portfolio screen 6.](docs/diagrams/test-runs.svg)](https://crowd-sand.vercel.app/docs#results)

| Recorded run | What the tests exercise |
| --- | --- |
| [76 backend tests](https://github.com/0xMudit/CROWD/actions/runs/49229721387) | Concurrent bids, retries, orders, provider adapters, streams, notifications, workers, discovery and scoring |
| [32 web tests](https://github.com/0xMudit/CROWD/actions/runs/49228545964) | Browsing, forms, checkout, seller tools, accessibility, API behavior and discovery |
| [6 practice portfolio tests](https://github.com/0xMudit/CROWD/actions/runs/49228545884) | Role selection, the portfolio walkthrough, live site links and mobile overview |

### Did every auction record the right leader?

![Three local tests. The one-lot run had 759 retries. Two ten-lot runs had 348 and 136 retries. Median and 95th percentile times include queueing and retries.](docs/diagrams/contention.svg)

**Yes, in these three local runs.** The runner checked that accepted prices rose strictly and that each auction’s leader and price matched the highest bid. In the busiest single listing, 40 synthetic buyers generated 759 retries. The test script automatically increased offers. Real buyers decide whether to pay more.

We also ran [100 synthetic bidders on an isolated GitHub-hosted stack](https://github.com/0xMudit/CROWD/actions/runs/49242200716): 100 accepted bids, zero errors, all auction invariants held. Its measured 57 bids/sec is a shared-runner observation, not a production capacity claim. [Read the run details and download the JSON report](docs/performance-testing.md#github-hosted-isolated-reference-run).

**Where is the bottleneck?** The slowest run had a 95th percentile time to acceptance of 43.93 seconds. Other builds were competing for resources. The timer includes queueing and retries, so these numbers cannot isolate database time or establish public traffic capacity.

[Compare the runs](https://crowd-sand.vercel.app/docs#results) · [Method and limitations](docs/performance-testing.md) · [Chart data](docs/metrics.json) · [Test runner](backend/perf/run_auction_load.py)

## Which engineering decisions are worth a closer look?

| Question | Design choice | Explore |
| --- | --- | --- |
| Can someone win at the last second? | A qualifying late bid adds two minutes, up to three times by default. | [Auction research](docs/research.md) |
| Can a recommendation change the winner? | Optional ranking uses views, saves and bids. Auction rules remain separate. | [Scoring](mobile/shared/discovery.ts) · [Data ownership](docs/source-of-truth.md) |
| How reliable are seller estimates? | Price regression trains on synthetic examples. Sellers choose their own starting price. | [Price model](backend/crowd/pricing.py) |
| Who can read a conversation? | The service checks participation. Admin demo access is read-only. | [Chat](deploy/vercel/backend/crowd/community.py) · [Wallet sign-in](deploy/vercel/backend/crowd/wallet.py) |
| Could nearby discovery cross city limits? | Search currently filters by city. [Uber’s H3 article](https://www.uber.com/in/en/blog/h3/) motivates a future experiment with coarse pickup areas. | [Proposed experiment](docs/research.md) |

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
| Reproduce bid contention in isolation | [Load testing and results](docs/performance-testing.md) · [Run on GitHub Actions](.github/workflows/auction-load.yml) |
| Check what CI runs | [Backend](.github/workflows/backend.yml) · [Hosted build](.github/workflows/practice.yml) |

## What remains before a commercial launch?

CROWD is a public practice beta. Checkout and fulfilment are simulated. A commercial launch still needs live marketplace payments and seller settlement, configured production media scanning, operational review of abuse and listing appeals, approved privacy retention and erasure policies, staging recovery drills, signed mobile builds with device QA, and representative capacity validation. See the [media](https://github.com/0xMudit/CROWD/issues/30), [abuse](https://github.com/0xMudit/CROWD/issues/31), [moderation](https://github.com/0xMudit/CROWD/issues/32), [privacy](https://github.com/0xMudit/CROWD/issues/33) and [deployment recovery](https://github.com/0xMudit/CROWD/issues/35) launch issues and the [operations guide](docs/operations.md).

Built by [Muditya Raghav](https://github.com/0xMudit). Contributions are welcome. Start with the [contributor guide](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md) and [security policy](SECURITY.md). Released under the [MIT license](LICENSE).
