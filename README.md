<div align="center">

<img src="deploy/vercel/web/public/favicon.svg" alt="" width="64">

# CROWD · Two bids. One winner.

**An India-first auction marketplace built with FastAPI, PostgreSQL, React and Expo.**<br>
What happens when two buyers bid the same amount and the winner loses their connection?

[**Try the live demo**](https://crowd-sand.vercel.app/) &nbsp; · &nbsp; [**Web & mobile tour**](https://crowd-sand.vercel.app/docs) &nbsp; · &nbsp; [**Interactive architecture**](https://crowd-sand.vercel.app/architecture) &nbsp; · &nbsp; [**Engineering case study**](docs/case-study.md)

[![Backend checks](https://github.com/0xMudit/CROWD/actions/workflows/backend.yml/badge.svg?branch=main)](https://github.com/0xMudit/CROWD/actions/workflows/backend.yml)
[![Practice build](https://github.com/0xMudit/CROWD/actions/workflows/practice.yml/badge.svg?branch=main)](https://github.com/0xMudit/CROWD/actions/workflows/practice.yml)
[![MIT license](https://img.shields.io/badge/license-MIT-5475cb)](LICENSE)

[![CROWD web marketplace with the bid walkthrough and live auction cards](docs/images/marketplace.jpg)](https://crowd-sand.vercel.app/)

</div>

## Try it in a minute

Open the [marketplace](https://crowd-sand.vercel.app/). Choose **Try the demo** and pick a role. No email, wallet or payment details are required.

| Role | What to try |
| --- | --- |
| **Buyer** | Open a listing, inspect the bid history, visit the seller and place a practice bid. |
| **Seller** | Create an auction from a sample or upload your own photos. Share its link with a second browser profile and watch a buyer bid. |
| **Admin** | Inspect aggregate activity, recommendation experiments and unusual bidding patterns in the read-only dashboard. |

This is a public portfolio demo. Practice bids and listings use a shared database. Use fictional details and photos you can share publicly. No funds, tokens or goods change hands.

## Web and mobile

<table>
<tr><th width="58%">Web · Seller profile</th><th width="21%">Mobile · Explore</th><th width="21%">Mobile · Auction</th></tr>
<tr>
<td><a href="docs/images/seller.jpg"><img src="docs/images/seller.jpg" alt="Seller storefront, followers, reviews and listings" width="100%"></a></td>
<td><a href="docs/images/mobile-browse.jpg"><img src="docs/images/mobile-browse.jpg" alt="React Native auction discovery screen" width="100%"></a></td>
<td><a href="docs/images/mobile-auction.jpg"><img src="docs/images/mobile-auction.jpg" alt="React Native auction detail screen" width="100%"></a></td>
</tr>
</table>

Select any screenshot to enlarge it. The mobile images show the [React Native client](mobile/) rendered with [Expo for web](docs/images/README.md). Native distribution and device testing remain separate milestones.

## How a bid survives a retry

1. **Two buyers submit ₹2,000.** Each request includes a distinct idempotency key. The server works in integer paise to keep amounts exact.
2. **One transaction locks the auction.** It checks the deadline, seller identity and minimum bid. The next transaction sees the committed price and must meet the new minimum.
3. **The first buyer loses the response.** Retrying the same request with the original key recovers the recorded bid. The buyer cannot accidentally bid twice.
4. **The clock runs out.** Settlement checks the reserve and records the outcome. A qualifying late bid can extend the deadline.

Read the [bid and settlement logic](backend/crowd/services.py), inspect the [concurrent minimum-bid test](backend/tests/test_marketplace.py) or follow the [sequence diagram](docs/case-study.md#race-and-retry).

**A measured result.** In an [isolated contention test](docs/performance-testing.md), 100 synthetic buyers competed across 10 auctions with up to 20 requests in flight. All 100 bids eventually succeeded after 136 conflict retries. Every recorded leader matched the highest accepted bid. The test measured correctness under contention. The slow p95 of 43.93 seconds leaves room for performance work.

## System design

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

## Run the project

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

## Project status

CROWD demonstrates auctions and simulated fulfilment. Live payments, production logistics, signed mobile releases and high-traffic capacity validation remain outside the public demo. Follow the [issue tracker](https://github.com/0xMudit/CROWD/issues) for ongoing work.

Built by [Muditya Raghav](https://github.com/0xMudit). Contributions are welcome. Start with the [contributor guide](CONTRIBUTING.md), [code of conduct](CODE_OF_CONDUCT.md) and [security policy](SECURITY.md). Released under the [MIT license](LICENSE).
