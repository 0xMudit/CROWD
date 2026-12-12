# Practice release runbook

The guest preview at port 8089 is the only release candidate. The studio at port 8088 exposes development features and must stay local. Use a clean checkout of a reviewed main commit. Record the commit, schema revision, image digests and asset archive hash in the release manifest. Never reuse a development volume or .env file.

Run `./package-practice.ps1` to write web.zip, api.tar, operations.zip and manifest.json under build/releases/<commit>. The package contains no credentials. Provision hosting and secrets separately.

## Environment separation

Use distinct staging and production networks, secret manager paths, database roles, backups and TLS certificates. Terminate TLS at the managed ingress. Accept only the chosen host, overwrite the client address at the trusted edge and configure Nginx real IP processing for that edge alone. Until this is set, every visitor may share a rate limit. Publish only the web service. Restrict service discovery to the private network. The current Compose database runs under the initial owner and is local only.

Run schema upgrades as a separate migration identity. Grant the runtime identity CONNECT, schema USAGE and SELECT, INSERT, UPDATE and DELETE on application tables, plus sequence access. Deny schema ownership and role creation. Mount independent secrets at runtime from the deployment environment. Rotate guest signing keys at the end of each campaign. Do not configure payment, KYC or push credentials in guest mode.

## Promotion

1. Build the web app with VITE_PUBLIC_PRACTICE=true and the practice API with the practice extra. Store immutable artifacts, dependency manifests and migration revision.
2. Back up staging, run Alembic once and start the practice seeder and settlement loop. Confirm the release exposes only the guest subset. Stop promotion if the guest can reach uploads, sign-in, moderation, seller actions or webhooks.
3. Verify guest registration, concurrent minimum bids, watchlist recovery, deadline extension, one winning order, retryable simulated checkout and expiration. Verify clean startup after a database interruption.
4. Require the same reviewed revision, healthy alert delivery, recent restore evidence and release-owner approval before production. Promote the same artifacts. No production workflow is enabled in this repository.

## Recovery

The on-call service owner stops writes at ingress and captures the request IDs and database revision. Roll back to the last compatible image when the schema is additive. If data changed incompatibly, restore to a new private database and keep the failed database isolated for diagnosis. Never drop the current volume during rollback.

Use encrypted PostgreSQL snapshots daily and continuous WAL archiving under a separate recovery key. Retain snapshots for 30 days with restricted restore permissions. Run an isolated restore drill before launch and monthly thereafter. Record recovery point and elapsed time against the 15-minute RPO and two-hour RTO. Reconcile outstanding auction leaders, order uniqueness, delivery state, previous erasure requests and worker leases. Resume one worker before reopening writes. Link the incident record and update the [operations guide](operations.md) after each drill.
