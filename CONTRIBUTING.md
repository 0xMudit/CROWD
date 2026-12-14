# Contributing to CROWD

Thanks for helping build CROWD. The project is an India-first auction marketplace; auction fairness, privacy, and exact money handling matter in every contribution.

## Choose the right application

The hosted [practice demo](deploy/vercel/README.md) has its own API and web overrides. Check [sources.json](deploy/vercel/sources.json) before editing. Shared files affect both builds. Add new release files to the manifest and run the hosted build from a fresh staging directory. Keep credentials, local device logs, archives and build output out of commits.

## Pick work

1. Browse the [open issues](https://github.com/0xMudit/CROWD/issues) and choose one that is not already assigned or in progress.
2. Comment that you plan to work on it. For a cross-cutting or provider-dependent issue, discuss the design before starting implementation.
3. Keep a pull request focused on one issue. Split large changes into smaller stories and link the parent epic.

Issues use `Epic:` for roadmap groups and `Feature:` for buildable stories. Labels show area, priority, and whether help is wanted. A `good first issue` is intended to be approachable without changing auction/payment invariants.

## Development setup

See [README.md](README.md) for local setup. Backend contributors should run:

```powershell
python -m pip install -e '.[dev]'
docker compose up -d postgres
alembic upgrade head
ruff check backend
ruff format --check backend
pytest -q
```

For web work, run `cd web`, `npm ci`, `npm test`, and `npm run build`.

For the API container path, copy `.env.example` to `.env`, set new local secrets, then run `docker compose up --build`.

## Branches and commits

- Branch from `main` using `feature/<issue-number>-short-name`, `fix/<issue-number>-short-name`, or `docs/<issue-number>-short-name`.
- Use focused commits with clear verbs, for example `Add bid retry state to web client`.
- Do not commit `.env`, tokens, provider credentials, identity documents, or generated local data.

## Pull requests

- Open a PR against `main` and include `Closes #<issue-number>` in the body.
- Fill in the PR template: user impact, implementation notes, tests/checks, screenshots for UI, and migration/operational notes when relevant.
- Keep API contracts backward-compatible where practical. Include an Alembic migration for schema changes and update OpenAPI/docs.
- Add tests for edge cases and failure behavior. For money, use integer paise; never floating point.
- Bidding invariants belong on the server/PostgreSQL. Do not trust client-side minimum bids, time, seller identity, order totals, or payment state.
- Request review when CI passes. Address feedback in follow-up commits and merge only when checks are green and the PR is approved by a maintainer.

## Design and security notes

Before adding a third-party identity, payment, shipping, storage, or messaging provider, document the decision and data-retention implications in the relevant issue. Keep PAN, OTPs, addresses, access tokens, and payment credentials out of logs. Use the private security reporting path in [SECURITY.md](SECURITY.md) for vulnerabilities; do not post exploit details in public issues.

## Code of conduct

Be respectful, constructive, and open to different experience levels. Focus criticism on code and decisions. Harassment, discrimination, and deliberate disclosure of private information are not acceptable. Maintainers may edit, close, or remove contributions that violate these expectations.

See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) for the full policy.
