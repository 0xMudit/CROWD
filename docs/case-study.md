# CROWD | One winner under concurrent bids

A bidder can lose connectivity after the database commits. A second buyer may submit the same minimum while a worker attempts to close the auction. The system must explain the outcome from committed state.

[Research, worked examples and limitations](research.md) · [Interactive Q&A](https://crowd-sand.vercel.app/docs#engineering)

## Context

```mermaid
flowchart LR
  Buyers --> CROWD
  Sellers --> CROWD
  Moderators --> CROWD
  CROWD --> Identity[Hosted identity checks]
  CROWD --> Checkout[Payment sandbox]
  CROWD --> Delivery[Email and push]
```

## Containers

```mermaid
flowchart LR
  Browser --> Nginx --> API[FastAPI]
  API --> DB[(PostgreSQL)]
  Settlement --> DB
  DB --> Publisher --> SQS --> Notifications
  Notifications --> DB
  Notifications --> SES
  Notifications --> SNS
  Provider -->|Signed callbacks| API
```

[Local practice](local-beta.md) embeds settlement inside FastAPI. SQS, SES, SNS and provider integrations are outside both local stacks. The public preview uses an explicit allowlist and polling. [SSE](../backend/crowd/auction_stream.py) depends on published outbox events.

## Race and retry

```mermaid
sequenceDiagram
  participant B as Buyer
  participant A as API
  participant D as PostgreSQL
  participant W as Worker
  B->>A: Submit amount and key
  A->>D: Lock key and auction
  alt Previously accepted
    D-->>A: Replay result or reject changed payload
  else Eligible
    A->>D: Commit bid, leader, deadline, key and outbox
  end
  A-->>B: Authoritative result
  W->>D: Claim due rows and skip locked rows
  alt Winner meets reserve
    W->>D: End auction, commit order and event
  else No sale
    W->>D: End auction without an order
  end
```

## Decisions and consequences

1. **Serialize each lot.** [Bid acceptance](../backend/crowd/services.py) locks one auction row. Unrelated lots proceed independently. A hot lot queues writes. See [measured contention](performance-testing.md) and the concurrent minimum bid case in [integration coverage](../backend/tests/test_marketplace.py).
2. **Use integer paise.** INR totals, reserves and increments use integers across storage and the API. This avoids binary rounding but requires explicit major-unit conversion at provider boundaries. See [schemas](../backend/crowd/schemas.py) and [adapter coverage](../backend/tests/test_payments_adapter.py).
3. **Persist accepted retries.** A key belongs to its actor and operation. A request hash detects changed amounts. Retry a lost response with the same key. A new bid needs a new key. See test_bid_minimum_idempotency_self_bid_and_extension in the marketplace suite.
4. **Settle in PostgreSQL.** [Worker](../backend/crowd/worker.py) batches skip locked rows and retry on the next tick. This trades immediate closure for bounded work. [Worker coverage](../backend/tests/test_worker.py) exercises restart and retry. The [publisher](../backend/crowd/outbox_publisher.py) independently retries transport. Consumers must tolerate duplicates.
5. **Keep money with the provider.** Redirects cannot certify payment. Signed callbacks and [reconciliation](../backend/crowd/payment_reconciliation.py) control provider transactions. Practice simulation writes a distinct event. Production payouts and live merchant onboarding remain separate milestones.

## Eight-minute demonstration

Start the private stack, sign in as studio@example.com and register a synthetic buyer in another browser profile before the talk.

- Minutes 0–1. Show the diagram and studio. Generate one ending music lot. It has three minutes remaining.
- Minutes 1–2. Find it by city and title, save it and bid immediately at the displayed minimum. A bid in the final 120 seconds can add two minutes.
- Minutes 2–4. Show masked history, self-bid rejection and stale minimum handling. Explain the retry branch above. Avoid a second accepted bid during the extension window.
- Minutes 4–6. Reopen Orders after the worker tick. Show the server total, add a fictional address and simulate payment. An unpaid order cannot ship.
- Minutes 6–8. In Studio record a fictional carrier and tracking reference. Reopen buyer Orders, confirm delivery and submit a rating. Explain moderation and the split between simulated and provider payments.

For a no-sale example, leave a reserve lot below reserve. See the [backlog](https://github.com/0xMudit/CROWD/issues) for native delivery, moderation, media scanning, hosting and recovery. Local measurements cannot establish production capacity.
