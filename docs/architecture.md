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

The settlement worker is embedded in the API process for this milestone. It uses PostgreSQL row locks with `SKIP LOCKED`, so running multiple API replicas does not make two replicas settle the same auction. Production should split this loop into a separately scaled worker deployment.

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

Order transitions are `awaiting_payment -> paid -> shipped -> delivered`. The Cashfree adapter creates one provider order per CROWD order with a deterministic idempotency key; it sends the server-owned total as INR and returns only a hosted checkout session. A signed Cashfree success event must match the provider order, exact amount and INR currency, arrive inside the checkout window, and have an address on the order. Event IDs are unique, so provider retries are safe. Failed/user-dropped sessions can be retried against the same hosted order. A late capture, a distinct success after an order is paid, or an amount mismatch is recorded as `late_success`/`manual_review` and never silently fulfils the order. Refunds, chargebacks, automated reconciliation, and seller settlement are production gates.

## Data and trust boundaries

| Data | Authority | Key invariant |
| --- | --- | --- |
| `users` | CROWD API | normalized unique email; password hash only |
| `auctions` | seller inputs plus bid service | start price positive; reserve not below start; end after start |
| `bids` | bid service only | positive paise; append-only history |
| `idempotency_records` | API | actor + operation + key unique; hash binds the payload |
| `orders` | settlement worker | one order per auction; positive total; explicit deadline |
| `order_claims` | settlement worker | each bidder gets one checkout opportunity |
| `payment_intents` | Cashfree adapter | one deterministic provider order per CROWD order; server total and INR; hosted session only |
| `payment_events` | signed provider webhook | provider event ID unique and order amount must match |
| `outbox_events` | same transaction as state change | no publish before business state commits |
| `audit_logs` | sensitive API transitions | immutable event record for seller verification/listing actions |

No payment credentials, PAN values, hosted payment sessions, or identity document images are stored. Cashfree's opaque hosted session is returned with no-store caching and fetched again from the provider when a buyer resumes checkout. The development seller verification stub validates a PAN-shaped string then discards it. Replace this with a certified KYC provider before production.

## Operational decisions

- PostgreSQL is mandatory for production bidding; `FOR UPDATE` and transaction advisory locks are correctness mechanisms.
- API and settlement worker share a deployment only for local/portfolio scope. Do not run scheduler work inside request handlers.
- Cashfree live mode stays disabled until provider approval of the marketplace/seller onboarding model, Easy Split and settlement configuration, production callback URLs, and operational/legal review.
- Outbox publishing is not yet implemented. The next step is a leased, retryable publisher with idempotent consumers and a dead-letter workflow.
- Real-time updates are not yet implemented. The outbox gives a safe foundation for WebSocket/SSE fanout without coupling bid commits to notification delivery.
- Payment-provider integration, reconciliation, distributed rate limits, abuse detection, fraud review, image scanning, carrier events, push/email delivery, admin appeals, observability/SLOs, privacy requests, tax and refunds remain production gates.
