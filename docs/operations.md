# Marketplace operations

## Moderation

Use authenticated POST /v1/auctions/{id}/reports with reason and evidence. Owners and reporters can read /v1/me/listing-cases. A moderator reads /v1/moderation/listings and submits an action and reason to POST /v1/moderation/listings/{case_id}. Hide blocks discovery, bidding and settlement. Removed lots close without new orders. Existing orders and bids are retained. Review hidden cases before the deadline. Restore allows settlement on the next tick if already due. A seller can submit one explanation to POST /v1/listing-cases/{case_id}/appeal. Another moderator resolves it. The seller gets an inbox notice.

GET /v1/moderation/risk lists rapid bids, alternating accounts, self-bid attempts and repeated payment failures. Investigate ownership and timing independently. POST /v1/moderation/risk/{id}?escalate=false dismisses a false positive. Escalation records a decision without changing bids. Request counters use shared PostgreSQL minute windows and hashed network addresses. Set AUTH_PER_MINUTE, HOOKS_PER_MINUTE, MEDIA_PER_MINUTE, BIDS_PER_MINUTE and WRITES_PER_MINUTE per deployment. Only trust forwarded addresses from a controlled proxy which overwrites the forwarding header. Local development defaults to proxy throttling only unless ENABLE_LIMIT=true.

## Privacy and retention targets

POST /v1/me/export and /v1/me/deletion/request require bearer authentication and the password in a JSON body. Use GET /v1/me/privacy and POST /v1/me/deletion/withdraw before completion. Review GET /v1/moderation/deletions. Before POST /v1/moderation/deletions/{id}, confirm there are no pending disputes, legal holds, fraud investigations or external fulfillment needs. A separate reviewer processes requests. Never include the password or downloaded archive in a ticket.

| Record | Operating target |
|---|---|
| Account and addresses | Minimize on approved erasure. Review pending requests within 7 days |
| Saved items, preferences, challenges and endpoints | Delete on approved erasure |
| KYC provider references | Restrict access and review annually with provider |
| Bids, orders, payment references and audit | Retain pseudonymous ledger, review annually for open claims and applicable obligations |
| Application logs | 14 days. No payloads, credentials or query strings |
| Encrypted backups | 30 days. Reapply erasure decisions before reopening restored data |
| Guest database | Separate from real accounts. Rotate after each practice campaign |

These are operational targets. Log and backup expiry require environment configuration. Free-text listings and evidence require a separate review for personal information.

## Initial service objectives

Scrape GET /internal/metrics per API process using a moderator token over an internal network. Keep it outside public ingress. Include request IDs in incident records. Do not log request bodies. A settlement worker and outbox publisher are required for hosted operation.

| Indicator | Objective and alert |
|---|---|
| API | 99.9% non-5xx monthly. Page at 1% errors over 10 minutes |
| Settlement | 99% within 30 seconds. Page after 60 seconds of overdue work |
| PostgreSQL | Alert on readiness loss for 30 seconds or persistent lock waiters for 2 minutes |
| Queue | Oldest unconfirmed event under 60 seconds. Alert above 120 seconds for 5 minutes when publisher enabled |
| Provider | Alert on 5% callback failures over 10 minutes, minimum 20 callbacks |
| Orders | Track paid, shipped and delivered against total outcomes. Investigate sudden conversion drops by cohort |

The service owner coordinates incidents. Pause new traffic if writes are unsafe. Preserve transaction and payment evidence. Restore into an isolated environment, migrate forward, reconcile provider events and verify worker ownership before reopening. Target 15 minutes of data loss or less and recovery within two hours. Measure these in staging before making availability claims.
