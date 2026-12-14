# CROWD · hosted practice edition

[Marketplace](https://crowd-sand.vercel.app/) · [Product tour](https://crowd-sand.vercel.app/docs) · [Architecture](https://crowd-sand.vercel.app/architecture)

The hosted edition runs a limited API on Vercel and stores practice data in PostgreSQL on Supabase. Its role selection, wallets, social features, request-driven settlement and database setup differ from the [local stack](../../docs/development.md).

## Rebuild from a clean checkout

Use Python 3.12 and Node 24. Run these commands from the repository root in PowerShell.

```powershell
python deploy/vercel/assemble.py
Set-Location build/practice-release
python -m compileall -q api backend tests
npm ci --prefix web
$env:VITE_PUBLIC_PRACTICE = "true"
npm run build --prefix web -- --outDir ../public --emptyOutDir
```

The assembler uses [sources.json](sources.json) to select each file. Keys are release paths. Values are paths in Git. Shared assets and components come from the main tree. Hosted variants live here. Edit the listed sources and add any new files to the manifest. To protect existing output, the script requires a new directory. Pass `--name my-release` to choose a different name under `build/`.

The [CI build](../../.github/workflows/practice.yml) assembles this directory without access to deployment credentials. Local browser state, project metadata and environment files are excluded. Serve the compiled `public/` directory and the Python function together using the [Vercel routes](vercel.json). A static file server alone cannot process bids.

## Independent sandbox

Use a fresh, isolated PostgreSQL database. The SQL scripts initialize the practice schema once. Never run the bootstrap against a populated service. In a private working copy, replace `__PASSWORD__` with a strong randomly generated role password. Apply `bootstrap.sql`, `wallet.sql`, `community.sql` and `storefront.sql` in order. Keep the populated script outside Git.

Configure the following server environment variables through the hosting provider.

| Variable | Purpose |
| --- | --- |
| `CROWD_DATABASE_URL` | Restricted `crowd_runtime` transaction pooler connection with `sslmode=require` |
| `JWT_SECRET` | Session signing |
| `PAYMENT_WEBHOOK_SECRET` | Independent webhook secret required by the API configuration |
| `VERIFICATION_CODE_SECRET` | Independent verification secret |

Use distinct high-entropy secrets. Anything prefixed with `VITE_` is visible to the browser. Review the HTTPS origins in [wallet.py](backend/crowd/wallet.py) before enabling wallet sign-in on another domain. Link the **assembled directory** to your own Vercel project. Review [.vercelignore](.vercelignore) before uploading.

Run the [storefront test](tests/storefront.py) with CROWD_DATABASE_URL set to an isolated database. The test wraps its fixtures in a transaction and rolls back. The [community smoke test](tests/practice_community.py) uses CROWD_TEST_ORIGIN and creates persistent accounts and listings. Point it only at a disposable practice site.

## Operating limits

- Demo sessions expire. The administrator view is read-only. A wallet signature creates a separate account.
- Images are verified and re-encoded as WebP. The shared PostgreSQL photo budget is 40 MB including expired and cancelled listings.
- Chat polls while open. Reports require manual review. For wider use, plan media retention, moderation and recovery.
- Catalog and order traffic triggers bounded settlement. A quiet site can show a delay before the next request.
- Model training runs offline. Recommendations, estimates and review signals never decide who wins.
- No money, tokens or goods change hands.
