# CROWD practice marketplace

On Windows with Docker Desktop and Node 24, run `./beta.ps1` from the repository root in PowerShell. Open http://127.0.0.1:8088. Stop with `./beta.ps1 -Stop`. The named Docker volume keeps orders. Keep the generated .env.beta and .beta-studio files private and together with this checkout across restarts.

## Walkthrough

1. Register a buyer with invented details. Use a unique example.com address and an Indian-format fictional mobile number. Confirm the two prefilled development codes. Never enter real identity, address or payment information.
2. Search Jaipur, save the vase and place a bid. The first vase ends about ten minutes after seeding. Last-minute bids can extend the deadline. Run the launcher again to replenish ended examples.
3. After settlement open Saved, then Orders. Review the address and total, save a fictional address and simulate payment. No funds move.
4. Open another browser profile and sign in as studio@example.com with the generated password in .beta-studio. In Studio, open Orders and enter an invented carrier and tracking reference. Do not ship anything.
5. Reopen Orders as the buyer, confirm delivery and rate the seller. Ratings await moderation. To create a new listing use Sell and the synthetic seller flow.

## Scope

This loopback-only stack uses development verification, simulated checkout, polling and an embedded settlement worker. It has no email or push worker. To inspect services use `docker compose --env-file .env.beta -f compose.beta.yaml ps`. The API and database have no published ports.

Keep this stack local. Before inviting outside users, provide authenticated access over HTTPS, replace development codes, configure provider sandbox credentials and hosted checkout, restrict image sources, enable moderation and reporting, review retention and backup recovery, and verify concurrent bidding and order transitions in staging. Never promote the practice database to production.

## Practice preview and data generation

Run `./practice.ps1` for the separate guest preview at http://127.0.0.1:8089. Use `./practice.ps1 -Stop` to stop it. This local preview uses a dedicated practice database, guest tokens in tab storage for three hours, an API allowlist, synthetic delivery and no payment credentials. Listings replenish every minute after expiry. Guest activity persists in the database after token expiry. Plan a retention job before external hosting. Keep .env.practice private. The HTTP loopback listener requires a separate TLS ingress for any public deployment.

Only the private studio at port 8088 offers **Generate practice listings**. Sign in as studio@example.com using .beta-studio. Choose a category and scenario or call `POST /v1/practice/seed` with a studio bearer token and JSON such as

```json
{"scenario":"ending","category":"music","count":3,"seed":42}
```

Use 1–32 items per batch. Scenarios include mixed, live, reserve, scheduled (starts in 15 minutes) and ending (three minutes left). Omit category for all eight. The optional seed controls Faker selections. Each request adds new auctions with unique IDs. The launcher only replenishes missing stock and adds [local images](practice-images.md) to earlier sample lots. The normal API has no generator route.
