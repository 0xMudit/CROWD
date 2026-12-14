# Source of truth

This document defines CROWD's authoritative system-of-record. It exists to keep ML/features advisory and prevent data drift.

## Authoritative (source of truth)

PostgreSQL transactional data, enforced by backend services/migrations, is authoritative:

- **Identity & access:** `users`, auth/session/JWT rules, verification records (`verification_challenges`, seller verification/KYC tables).
- **Marketplace state:** `auctions`, `bids`, `watchlist`, `order_claims`, `orders`.
- **Money/payment state:** `orders` payment/shipping/refund fields, `payment_intents`, `payment_events`, webhook idempotency/reconciliation records.
- **Moderation/control state:** `seller_reviews`, `seller_review_reports`, `listing_cases`, audit records.
- **Operational delivery state:** `outbox_events`, `notification_deliveries`, worker heartbeats/idempotency records.

Authoritative decisions are made only by deterministic server-side rules:
- bid acceptance/min increment/anti-sniping (`services.place_bid`)
- auction close/winner/order creation (`services.close_due_auctions`)
- unpaid-order expiry/second-offer (`services.expire_unpaid_orders`)
- payment state transitions/webhook handling
- auth/permissions/verification gates

## Derived / advisory (not source of truth)

These may inform UX, ranking, reminders, or moderator review, but must never override authoritative state:

- **ML outputs:** price suggestions, listing triage/risk flags, sell-through/quality scores, bidder/payment-completion risk scores. Stored only as advisory response data or audit metadata when needed.
- **Event analytics:** `user_events` (privacy-safe interaction signals) for personalization/measurement.
- **Caches:** Redis/ML response cache (safe fallback; can be dropped anytime).
- **Ranking/search relevance:** personalized ordering and semantic matching affect presentation only.
- **Notification timing heuristics:** risk may only adjust non-authoritative reminder timing; required/security/order-state notifications remain policy-driven.

## Rules

1. ML must not write or decide authoritative auction/bid/order/payment/verification state.
2. If ML/cache/events are missing or wrong, core flows must still behave correctly.
3. Risk/fraud signals require human/policy action; no automatic punishment/blocking from ML alone.
4. Cache keys/derived tables are rebuildable; PostgreSQL transactional rows are the record.
5. Any new ML feature must document: inputs, output, advisory scope, fallback, and owner.
