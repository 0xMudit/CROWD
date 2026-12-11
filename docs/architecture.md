# Architecture notes

## Context

CROWD is an India-first auction marketplace. The initial release is a modular monolith backed by PostgreSQL. It keeps the auction's winning state, bids, order, and outbox event in one transactional boundary. This is intentional: auction correctness matters more than splitting the first release into independently deployed services.

```mermaid
flowchart LR
  Web[Web client] --> API[FastAPI API]
  Mobile[Mobile client] --> API
  API --> PG[(PostgreSQL)]
  Worker[Settlement worker loop] --> PG
  PSP[Payment provider] -->|signed webhook| API
  API --> Outbox[(Transactional outbox)]
  Outbox -. next milestone .-> Queue[Durable event queue]
  Queue -. next milestone .-> Notify[Notifications / email / push]
```

Settlement uses a bounded batch of due auctions and expired orders, claimed with PostgreSQL row locks and `SKIP LOCKED`; every transition commits with its outbox event. A tick is safe to retry after process failure. The same worker can run inside the API in development or as `python -m crowd.worker`; production API processes should set `SETTLEMENT_WORKER_ENABLED=false` and deploy one or more standalone worker replicas. `SETTLEMENT_WORKER_BATCH_SIZE` (1–500) bounds each claim and `SETTLEMENT_WORKER_POLL_SECONDS` (1–3600) sets the retry interval. A failed tick retries on the next interval, and the worker stores only a stable error code in its heartbeat. `/health/worker` reports heartbeat age, successful ticks, processed count, and consecutive failures. `docker compose up --build` runs a separate worker service alongside the API.

## Bid acceptance boundary

A request must authenticate, include an idempotency key, be a non-seller bidder, and target an open auction inside its start/end window. The service takes an advisory transaction lock for the caller's idempotency key, then locks the auction row. It calculates the current minimum in integer paise, appends the bid, updates the leader, applies bounded anti-sniping extension, records the replay response, and appends the outbox event in the same transaction.

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant P as PostgreSQL
  C->>A: POST bid + Idempotency-Key
  A->>P: Lock actor/key and auction row
  A->>P: Check status, time, seller, minimum
  alt Invalid or stale request
    A-->>C: 4xx; no bid written
  else Accepted
    A->>P: Bid + leader + replay result + outbox
    P-->>A: Commit
    A-->>C: Accepted bid and next minimum
  end
```

Rules: prices are exact integer paise; the first accepted bid may equal the start price; later bids must meet the next increment; a seller cannot bid on their own listing; a duplicate key and identical payload returns the stored result; reusing a key with a different payload is a conflict; near-close bids extend two minutes up to three times; after that, a bid can still be accepted only before the actual end timestamp.

## Auction and order lifecycle

`draft -> active -> ended` is the normal path; `draft -> cancelled` and `active -> cancelled` are allowed only when there are no bids. An active auction is closed once by the worker. When a reserve exists and is not met, the auction ends without an order. Otherwise one unique order is created for the leader with a 48-hour payment deadline. If an unpaid offer expires, the order is offered to the next unclaimed bidder at or above reserve. The same order row is reassigned; a claim table prevents repeatedly offering it to a bidder who already timed out. If no eligible bidder remains, the order is cancelled.

Order transitions are `awaiting_payment -> paid -> shipped -> delivered`; a completed full refund or lost chargeback ends in `refunded`. Checkout stores an integer-paise breakdown for winning item price, seller-flat shipping, platform fee, tax, and total. The current pilot policy charges seller-configured flat shipping (up to ₹100,000), adds no CROWD platform fee, and leaves tax at zero/unconfigured; this is a prototype policy and must be replaced after seller/tax classification and legal review before production. The buyer summary endpoint is private and reports missing address fields and eligibility. The payment intent uses the persisted order total; browser-submitted amounts are never accepted. Order rollover changes the item price and recalculates the total while preserving the seller's shipping amount.

Shipment details are separate from the buyer's address. Sellers can dispatch or update the carrier and tracking reference after payment; carrier callbacks require an HMAC signature and match the active order, carrier, and tracking reference. Event IDs are idempotent, invalid transitions are rejected, and out-of-order provider timestamps are retained in the hash-chained history without regressing the latest state. Delayed, exception, and lost statuses are visible to both parties; exception/lost parcels enter a moderator queue where moderators can contact the carrier or use the existing refund workflow. Buyer confirmation is blocked during delivery exceptions and payment disputes.

## Data and trust boundaries

| Data | Authority | Key invariant |
| --- | --- | --- |
| `users` | CROWD API | normalized unique email; password hash only |
| `auctions` | seller inputs plus bid service | start price positive; reserve not below start; end after start |
| `bids` | bid service only | positive paise; append-only history |
| `idempotency_records` | API | actor + operation + key unique; hash binds the payload |
| `orders` | settlement worker | one order per auction; positive total; explicit deadline |
| `auctions.shipping_paise` | seller while draft | flat INR amount, bounded to keep order totals in PostgreSQL integer range |
| `orders` price fields | auction close and rollover services | item + shipping + platform fee + tax equals stored payable total in paise |
| `order_shipments` | seller and carrier callback | one current carrier/tracking pair and normalized shipment state per order |
| `shipment_events` | seller dispatch and signed carrier callbacks | unique event identity and SHA-256 chain linking normalized status transitions |
| `worker_heartbeats` | settlement worker process | one heartbeat per process; operational error code only, no exception text or customer data |
| `order_claims` | settlement worker | each bidder gets one checkout opportunity |
| `payment_intents` | Cashfree adapter | buyer/deadline snapshot and ordered attempt per CROWD order; server total and INR; hosted session only |
| `payment_events` | signed provider webhook | provider event ID unique; body hash and normalized provider references, no raw webhook body |
| `payment_event_anomalies` | reconciliation service | body mismatch or payment evidence mismatch; moderator resolution and no provider secrets |
| `payment_refunds` | moderator API and signed provider webhook | idempotent request, reserved amount, terminal provider status |
| `payment_disputes` | signed provider webhook | dispute evidence; open cases block fulfilment |
| `outbox_events` | same transaction as state change | no publish before business state commits |
| `audit_logs` | sensitive API transitions | immutable event record for seller verification/listing actions |

No payment credentials, PAN values, hosted payment sessions, or identity document images are stored. Cashfree's opaque hosted session is returned with no-store caching and fetched again from the provider when a buyer resumes checkout. The development seller verification stub validates a PAN-shaped string then discards it. Replace this with a certified KYC provider before production.

## Operational decisions

- PostgreSQL is mandatory for production bidding; `FOR UPDATE` and transaction advisory locks are correctness mechanisms.
- API and settlement worker may share a process in development; deploy standalone worker replicas in production and set API workers disabled.
- Cashfree live mode stays disabled until provider approval of the marketplace/seller onboarding model, Easy Split and settlement configuration, production callback URLs, and operational/legal review.
- Outbox publishing is not yet implemented. The next step is a leased, retryable publisher with idempotent consumers and a dead-letter workflow.
- Real-time updates are not yet implemented. The outbox gives a safe foundation for WebSocket/SSE fanout without coupling bid commits to notification delivery.
- Cashfree remains sandbox-only. Marketplace seller onboarding/split settlement, provider acceptance, refunds and disputes operational review, distributed rate limits, abuse detection, fraud review, image scanning, carrier events, push/email delivery, admin appeals, observability/SLOs, privacy requests, and tax remain production gates.
