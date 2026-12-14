# Local development and API reference

The local stack covers listings, bidding and the post-auction order lifecycle. Prices are integer paise throughout the API. Clients format them as INR.

[Hosted practice build](../deploy/vercel/README.md) · [Architecture case study](case-study.md)

## Local web beta

Run `./beta.ps1` in PowerShell with Docker Desktop and Node 24. See the [practice marketplace walkthrough](local-beta.md) for buyer and seller access. Use synthetic data only.

## Start locally

Requirements: Python 3.12+, Docker Desktop, Git.

1. Copy `.env.example` to `.env` and replace the JWT, payment webhook, and verification secrets with independent random values (at least 32 bytes each).
2. Start PostgreSQL and the API: `docker compose up --build`.
3. Open interactive API docs at <http://localhost:8000/docs> and health checks at `/health/live` and `/health/ready`.

For local Python development, create a virtual environment, install `pip install -e '.[dev]'`, start only PostgreSQL with `docker compose up -d postgres`, then run `alembic upgrade head` and `uvicorn crowd.main:app --reload --app-dir backend`.

> The `/v1/seller/verification/demo` and `/v1/orders/{id}/demo-payment-intent` routes exist only when `APP_ENV=development`; they do not verify identity or take payment. Never submit real PAN, Aadhaar, documents, or selfies to the development flow. Hosted checkout is disabled until Cashfree sandbox credentials are configured.

### Hosted payment checkout

The first provider adapter targets Cashfree PG hosted checkout. Set `CASHFREE_CLIENT_ID` and `CASHFREE_CLIENT_SECRET` to sandbox credentials to enable `POST /v1/orders/{id}/payment-intent`. CROWD supplies the authoritative order total in INR and returns only the Cashfree session required by the web or mobile SDK. The checkout requests UPI, credit/debit card, and net-banking options. Set `PAYMENT_NOTIFY_URL` to a reachable Cashfree webhook URL for callback testing. Cashfree webhook signatures use the exact raw body and `x-webhook-timestamp`; callbacks are de-duplicated before order transitions. Browser redirects do not mark an order paid.

The hosted session token is returned with `Cache-Control: no-store` and is never stored or logged by CROWD. A retry fetches the session from Cashfree using the existing provider order reference. CROWD does not collect payment credentials. Production mode is deliberately unavailable in this adapter because provider-linked seller onboarding and marketplace settlement have not been implemented. Before live activation, obtain written provider approval for the marketplace model, implement seller KYB/onboarding and Easy Split settlement, and complete contractual, legal, privacy, and operational review. Refund, chargeback, late-success reconciliation, and vendor settlement automation are separate launch gates.

### Seller identity verification

Seller KYC uses a provider adapter with OKYC as the initial integration target. In local development, the app shows a synthetic-data-only demo unless a complete `sk_test` configuration is provided. Hosted sessions require `SELLER_KYC_PROVIDER=okyc`, `OKYC_SECRET_KEY`, `OKYC_WORKFLOW_ID`, and a high-entropy `OKYC_WEBHOOK_SECRET`; configure the webhook URL `/v1/webhooks/kyc` in the provider dashboard. CROWD stores only the provider session ID, normalized state, bounded reason code, timestamps, and webhook event IDs. It does not persist the hosted session URL, PAN, Aadhaar, documents, selfies, or provider evidence. The hosted URL is returned only to the signed-in seller and must not be logged. Sandbox sessions must use provider sandbox values; the provider documents that real uploaded media can still be processed by real models even with test keys.

Non-development environments require an `sk_live` key and otherwise fail readiness. Before handling real applicants, complete vendor and security review, verify contractual retention/deletion, residency and subprocessors, and obtain legal/privacy review for DPDP obligations. Store credentials in a secret manager. These operational approvals and credentials are not part of the portfolio sandbox implementation.

### Seller reputation and review moderation

Public seller profiles expose only display name, city, seller-verification state, delivered-sale count, and approved review aggregates/text. Buyers can submit one rating for a delivered order; submissions remain private until moderation. Reviews are immutable after submission. Authenticated members can report published reviews; three distinct open reports temporarily hide a review. Moderators use the `/v1/moderation/seller-reviews` and `/v1/moderation/seller-review-reports` API routes to approve/reject/hide reviews and resolve/dismiss reports. Review authors are shown publicly only as “Verified buyer.”

The initial moderator bootstrap is the `users.is_moderator` flag, which cannot be set through any public API. An authorized operator must grant it through restricted database administration and record the change in the deployment audit trail. Never share database credentials with contributors; the admin console and full role lifecycle are tracked separately.

### Account contact verification

New accounts must verify both email and an Indian mobile number before login or any authenticated marketplace action. Codes are single-use, expire after 10 minutes, allow five guesses, and have a one-minute resend cooldown plus per-contact and per-requester rate limits. Registration returns a non-enumerating response; duplicate registration and provider failure use the same response. Delivery runs after the response, and a provider failure is logged by channel only; the user can safely request another code after 60 seconds. Challenge records keep only keyed code/contact/requester digests and are purged 24 hours after creation. In local development, the web signup flow shows the code only when `ALLOW_DEV_VERIFICATION_CODES=true`; production never returns it.

The production delivery adapter uses Amazon SES v2 for email and AWS End User Messaging SMS for Indian SMS. Set `VERIFICATION_PROVIDER=aws`, a high-entropy `VERIFICATION_CODE_SECRET`, the verified SES sender, an approved SMS origination identity, and the India Entity ID and Template ID. Set the SMS region to `ap-south-1` (Mumbai) or `ap-south-2` (Hyderabad). India local routes require DLT-registered sender/template details and the message must match the registered template exactly; see [AWS India sender registration](https://docs.aws.amazon.com/sms-voice/latest/userguide/registrations-sms-senderid-india.html), [India route and region requirements](https://docs.aws.amazon.com/sms-voice/latest/userguide/registrations-sms-senderid-india-routes.html), and [required Entity ID and Template ID parameters](https://docs.aws.amazon.com/sms-voice/latest/userguide/registrations-sms-senderid-india-specify-ids.html). The service readiness endpoint stays unavailable until delivery is configured. AWS account setup and DLT registration are deployment prerequisites.

### Seed the local marketplace demo

After PostgreSQL is running and migrations have been applied, seed a repeatable set of Indian demo accounts and auctions:

```sh
python -m crowd.seed_demo
```

Run it from the repository root after `pip install -e '.[dev]'` and `alembic upgrade head`. The seed command refuses to run unless `APP_ENV=development`. It upserts only its fixed demo users and auction IDs and recreates bids for those auctions; it leaves other records alone. Sample login for the web app and API:

| Role | Email | Password |
| --- | --- | --- |
| Seller | `seller@crowd.example.com` | `CrowdDemo!2026` |
| Buyer | `buyer@crowd.example.com` | `CrowdDemo!2026` |
| Buyer | `buyer2@crowd.example.com` | `CrowdDemo!2026` |

All demo contact-verification timestamps and Indian phone numbers are fixture values; they do not establish real contact ownership. The seller is marked verified only in this local development fixture. Never reuse these credentials in a deployed environment. To reset the local database completely, stop Compose and remove its local volume with `docker compose down -v`, then start PostgreSQL again, run `alembic upgrade head`, and rerun the seed command. **Removing the volume permanently deletes all data in that local CROWD database.**

## Architecture

- **API:** FastAPI modular monolith, synchronous SQLAlchemy sessions, explicit versioned JSON routes.
- **System of record:** PostgreSQL. Bid placement takes a `SELECT ... FOR UPDATE` lock on the auction row so two API replicas cannot accept the same minimum bid concurrently.
- **Money:** integer paise; progressive bid increments are ₹100, ₹500, ₹1,000, and ₹5,000 as price bands rise. Never use floating point.
- **Auction settlement:** a background worker closes expired auctions and creates at most one order per auction. Near-close bids extend by 2 minutes, at most 3 times. Unpaid winning offers expire and move to the next unclaimed eligible bidder above the reserve.
- **Reliability:** request idempotency keys for bids; signed, de-duplicated payment webhooks; transactional outbox rows for events; audit trail for sensitive state transitions.
- **Identity:** Argon2id password hashes and short-lived signed access tokens; normalized email; Indian phone and PIN-code validation. Seller KYC uses hosted provider sessions, normalized state, and signed, deduplicated callbacks; ratings are tied to delivered orders and held for moderation.
- **Observability:** liveness and database readiness endpoints. CI runs migrations, lint, and integration tests against PostgreSQL.

Outbox events are committed with their business transaction, leased in bounded batches with PostgreSQL `SKIP LOCKED`, and published by a separate worker to Amazon SQS Standard. A worker crash after SQS accepts a message but before PostgreSQL records success can produce a duplicate; consumers must deduplicate on the stable `event_id` in the message. Failed sends retry with capped exponential backoff, storing only a sanitized error code. After `OUTBOX_MAX_ATTEMPTS`, the event remains visible as a PostgreSQL dead letter for moderator investigation; its payload is never exposed by the moderation API. Set `OUTBOX_SQS_QUEUE_URL` to an SQS Standard queue and grant the worker's AWS role `sqs:SendMessage` on that queue. Credentials use the normal AWS SDK provider chain. Start the optional Compose worker with `docker compose --profile outbox up outbox-publisher`; it requires the queue URL. Tune `OUTBOX_PUBLISHER_BATCH_SIZE`, `OUTBOX_PUBLISHER_POLL_SECONDS`, `OUTBOX_LEASE_SECONDS`, and `OUTBOX_MAX_BACKOFF_SECONDS` for deployment capacity. `/health/outbox` reports pending/dead-letter counts and publisher heartbeat freshness. Settlement runs in the API process for local development and as a separate `python -m crowd.worker` process in Docker Compose or production. Set `SETTLEMENT_WORKER_ENABLED=false` on production API instances; tune `SETTLEMENT_WORKER_BATCH_SIZE` and `SETTLEMENT_WORKER_POLL_SECONDS` for worker capacity. `/health/worker` reports heartbeat freshness and recent failure state. PostgreSQL row locks with `SKIP LOCKED` are the cross-replica correctness boundary; an in-memory lock is never used for bidding or settlement.

Notifications consume the same SQS queue through a separate `python -m crowd.notification_worker` process. The worker persists one deduplicated inbox item per event and recipient, then creates email/push channel deliveries with leases, retry/backoff, opt-out checks at send time, and dead-letter visibility. Notification copy is deliberately generic and excludes order totals, addresses, phone numbers, tracking references, and payment details. Users manage `bidding`, `orders`, `shipping`, and `security` preferences at `/v1/me/notification-preferences`; required payment/security notices cannot be muted. Email delivery requires a verified email and configured SES sender. Push requires an SNS mobile platform application ARN for each platform and a device token registered with the authenticated API. CROWD stores a SHA-256 device token key and SNS endpoint ARN, never the raw token. Start both workers with `docker compose --profile outbox --profile notifications up outbox-publisher notification-worker` after setting the queue URL, SES sender, SNS platform ARNs, and the worker role permissions. `/health/notifications` reports worker freshness and delivery backlog; moderators can inspect redacted exhausted delivery records. SQS should have a configured redrive policy and dead-letter queue for malformed/unprocessable messages.

The public read-only `/v1/auctions/{id}/stream` endpoint uses SSE and only emits auction events after the outbox publisher confirms them. Each initial connection, or a reconnect with an unknown/expired cursor, gets an authoritative redacted snapshot. Browsers resume from `Last-Event-ID`; the endpoint excludes bidder identity and all raw outbox payload fields. The per-process defaults cap streams at 1,000 total and 100 per auction, send heartbeats, and page at most 100 events between writes. Tune `AUCTION_STREAM_MAX_CONNECTIONS`, `AUCTION_STREAM_MAX_PER_AUCTION`, `AUCTION_STREAM_POLL_SECONDS`, and `AUCTION_STREAM_HEARTBEAT_SECONDS` per API replica. Reverse proxies must allow streaming responses without buffering. Clients must re-fetch `GET /v1/auctions/{id}` after reconnect and use normal detail polling when SSE is unavailable; the bid API remains authoritative.

## Implemented flows

1. Register with an email and Indian mobile number, verify both contact codes, and then receive a bearer token from `/v1/auth/token` (or the final verification response).
2. Start seller verification at `/v1/seller/verification/session`; the provider redirects the seller through a hosted flow and CROWD unlocks seller listing only after a signed provider callback is reconciled. In development without a provider key, the synthetic-data-only demo route remains available.
3. Create a draft listing, then publish it. Draft-only edits and cancellation are enforced.
4. Browse active auctions, inspect masked bid history, add/remove watchlist entries, and place bids with an `Idempotency-Key` header.
5. The worker settles an ended auction when the reserve is met; the winning bidder gets one order and a 48-hour checkout window.
6. Set a validated delivery address, request a Cashfree sandbox hosted session, then exercise the signed callback. Seller marks paid orders shipped; buyer confirms delivery.
7. Buyers can rate a seller after delivery. Ratings are public only after moderator approval; review reports temporarily hide a review after three distinct reports.

## API map

- `POST /v1/auth/register`, `POST /v1/auth/token`, `GET /v1/me`
- `POST /v1/seller/verification/demo` (development only), `POST /v1/seller/verification/session`, `GET /v1/seller/verification`
- `POST /v1/auctions`, `PATCH /v1/auctions/{id}`, `POST /v1/auctions/{id}/publish`, `POST /v1/auctions/{id}/cancel`
- `GET /v1/auctions`, `GET /v1/auctions/{id}`, `GET /v1/auctions/{id}/bids`, `GET /v1/categories`
- `POST /v1/ml/price-suggestion`, `POST /v1/ml/listing-triage` (verified seller, advisory)
- `GET /v1/moderation/bid-risk/{auction_id}/{user_id}` (moderator, advisory)
- `GET /v1/auctions/{id}/stream` (public read-only SSE, supports `Last-Event-ID`)
- `GET /v1/auctions/{id}/stream` (public read-only SSE, supports `Last-Event-ID`)
- `POST /v1/auctions/{id}/bids` (`Idempotency-Key` required), `PUT/DELETE /v1/auctions/{id}/watchlist`
- `GET /v1/me/watchlist`, `/v1/me/bids`, `/v1/me/orders`
- `PUT /v1/orders/{id}/shipping`, `GET /v1/orders/{id}`, `POST /v1/orders/{id}/payment-intent` (Cashfree hosted checkout), `POST /v1/orders/{id}/demo-payment-intent` (development stub)
- `POST /v1/orders/{id}/mark-shipped`, `POST /v1/orders/{id}/confirm-delivery`
- `GET /v1/sellers/{id}`, `POST /v1/orders/{id}/seller-review`, `POST /v1/seller-reviews/{id}/reports`
- `GET /v1/moderation/seller-reviews`, `POST /v1/moderation/seller-reviews/{id}/decision`, `GET /v1/moderation/seller-review-reports`, `POST /v1/moderation/seller-review-reports/{id}/decision`
- `POST /v1/webhooks/payments/cashfree` (Cashfree timestamp + exact raw body HMAC)
- `POST /v1/webhooks/payments` (development-only manual sandbox HMAC)
- `POST /v1/webhooks/kyc` (OKYC HMAC-SHA256 over the exact raw body with a five-minute timestamp window)
- `GET /health/live`, `GET /health/ready`
- `GET /health/outbox`, moderator `GET /v1/moderation/outbox/dead-letters`
- `GET/PUT /v1/me/notification-preferences`, `GET /v1/me/notifications`, `POST /v1/me/notifications/{id}/read`
- `POST /v1/me/push-devices`, `DELETE /v1/me/push-devices/{id}`, `GET /health/notifications`, moderator `GET /v1/moderation/notification-deliveries`

## Deliberate production gates

Before a real launch: obtain provider approval for CROWD’s marketplace and seller-onboarding model; configure merchant/vendor onboarding and settlements; complete payments/KYC due diligence and legal/privacy/security review; build refunds, chargeback and late-payment reconciliation; add Redis-backed distributed rate limits, abuse/fraud controls, image upload scanning, shipping-carrier integration, notification delivery, DPDP-aligned retention/export/deletion, admin moderation/appeals, tax invoices, and SLO dashboards. Keep secrets in a managed vault, use TLS, and separate API and worker deployments. Do not put card or UPI credentials through this API.

## Contributing

CROWD is open source (MIT). It accepts focused pull requests. Start with an open `Feature:` issue, comment before taking it, and submit a small PR that closes the issue.

- [LICENSE](../LICENSE)
- [CONTRIBUTING.md](../CONTRIBUTING.md)
- [CODE_OF_CONDUCT.md](../CODE_OF_CONDUCT.md)
- [SECURITY.md](../SECURITY.md)
- [Issue templates](../.github/ISSUE_TEMPLATE)

## Source of truth

- **Authoritative (system of record):** PostgreSQL transactional data + deterministic backend rules (bids, auction settlement, orders, payments, verification, moderation/audit). See [docs/source-of-truth.md](source-of-truth.md).
- **Derived/advisory (not authoritative):** ML suggestions/scores, `user_events` analytics, Redis cache, and personalized/semantic ranking. These can be rebuilt or dropped and must never override money/bid/settlement/payment decisions.

## Performance testing

Use the isolated PostgreSQL/API stack and bounded auction load runner described in [docs/performance-testing.md](performance-testing.md). It refuses remote targets and keeps generated reports out of Git.

## Web client

The React + Vite + TypeScript shell lives in `web/`. Start the API with Docker Compose, then run `cd web`, `npm ci`, and `npm run dev`. Set `VITE_API_BASE_URL` in `web/.env.local` when the API is not at `http://localhost:8000`. The access token stays in memory for the current tab; signing in again is required after a refresh.
