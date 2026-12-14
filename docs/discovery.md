# CROWD discovery and pricing

## Try the private beta

Sign in on port 8088 and select **Enable account picks** under **Across your devices**. Open a live lot owned by another seller and return to Discover. Save another lot or place a practice bid. Open the same account on mobile to see the updated picks. Choose **Turn off & delete history** to clear account personalization. The session spotlight has a separate control. Public guest mode has only the session spotlight and similar auctions.

A verified seller can enter a category, condition and starting price in Sell and choose **Estimate closing price**. The advisory estimate never changes the starting price, reserve, bid minimum or winner. Local estimates use synthetic examples from ₹200 to ₹75,000 and assume a sale. They do not measure real demand.

## Data flow

- PUT /v1/discovery/preferences with an enabled boolean manages per-account opt-in. Turning it off deletes the signal rows and consent. Business records such as orders, bids and the watchlist remain. Privacy export and approved account erasure include discovery data.
- POST /v1/discovery/views/{auction_id} records signed-in views. Successful saves, unsaves and accepted bids supply additional signals. Only the user ID, lot ID, event kind and timestamp are used. Replays are skipped. Repeated views within six hours do not increase weight.
- GET /v1/discovery/picks uses up to 200 recent signals within 30 days. A new signal prunes expired and excess rows. Inactive accounts may retain older unused rows until the next event, withdrawal or erasure. No background purge is configured.
- GET /v1/discovery/similar/{auction_id} compares live lots in the same category. Content ranking uses normalized title tokens, category, condition and starting price bands. Account ranking blends a normalized content score (70%) with an opt-in co-interest score (30%) when consenting shoppers share recent positive interactions. A bid weighs 5, a save 3, a view 1 and removal replaces a save with −2; signals decay with a seven-day half-life. Co-interest is built from the prior 30 days of views, saves and bids and counts distinct opted-in accounts. Up to six results come from the next 500 eligible lots by closing time. Without personal or co-interest signals, cold starts use closing time. The main list keeps its own order.
- POST /v1/discovery/forecast is restricted to verified sellers. Outside development, forecasts require simulated checkout to be off and at least 50 comparable delivered orders. The model uses at most 300 recent same-category orders within a factor of three of the start price, reserving the newest 20% for interval calibration. Fit and prediction use paise and the item price excluding fees. Keep production and demo databases separate.

## Reproduce the demo

From the repository root install the practice extra and run the following commands.

    python -m pip install -e ".[practice]"
    python -m crowd.train_demo --seed 42

The generator writes sales.jsonl, events.jsonl and demo_weights.py under build/discovery-demo. These files never enter the marketplace database. Events are test fixtures. Per-category regressions predict log closing-price uplift using the start price and condition. Each uses 96 generated training sales and 24 holdout sales. The CLI prints synthetic holdout mean absolute error in paise. Review the generated parameters before copying demo_weights.py to backend/crowd. Evaluate against a time-separated real dataset before relying on the forecasts. Recommendation quality has not been measured with real users.

## Seller and moderator tools

Verified sellers can open Seller Studio → View insights on web or Sell → Seller insights on mobile. Paid item value sums the item portion of paid, shipped and delivered orders whose auctions ended in the last 30 days. Current live saves use a separate snapshot. Bid volume and distinct bidders use bid timestamps. Seeded auctions appear in local totals.

Sign in as a moderator at http://127.0.0.1:8088/?review=1 and choose Load review. GET /v1/discovery/review enforces the moderator role. It considers the 200 highest-volume lots with at least eight bids during the last day. It flags concentrated or rapid bidding and compares bids per bidder with the median and median absolute deviation of up to 1,000 lots in the preceding 14 days. That comparison needs 20 reference lots. These signals can flag legitimate enthusiasts. They are leads for manual review only.

## Search

Enter “ghadi under ₹5,000” and choose Smart search. The search service maps a small English, Hindi and Hinglish vocabulary to common concepts, scores title, category, condition, location and description overlap and recognizes an upper price bound. It scans up to 500 live lots ending soon and returns up to eight results independently of the standard grid filters. This is a dictionary-based search baseline.

Find by photo requires a signed-in private account. JPEG, PNG and WebP still images up to 2 MB are normalized in memory and matched by colour layout and gradient distance. It checks local covers among the next 100 live lots and returns up to six matches with mean descriptor distance at most 30. This cutoff was chosen against the small seed catalog and may miss other views of an item. It never fetches external URLs. Images are not added to listings or the training dataset. This method does not identify brands or authenticate items.

## Experiment and operations

Opted-in accounts are assigned by UUID parity to relevance or variety. Variety moves third and subsequent lots from one category behind the first two from other categories. The service stores the first nonempty slate of up to six IDs per 30-day period and one timestamp if a listed recommendation is opened via the picks row within 24 hours. The moderator report counts served accounts, not verified screen impressions. Incomplete observation windows, limited data and cross-session activity can skew rates. Do not infer a winner from these raw counts. Disabling account picks or erasing an account removes its assignment and outcomes. The 200-signal cap applies to interaction history separately. Prometheus counters crowd_recommendation_sets_total and crowd_price_forecasts_total break down requests by variant and model source.

The hybrid score is advisory and never changes bid eligibility, auction ordering, winner selection or settlement. The co-interest query joins active consent rows and excludes the account being ranked. A deterministic synthetic fixture compares single-query held-out Hit Rate@6 against the cold-start order. This proves the scoring path can surface a known held-out positive, not that it improves real-world relevance. For a meaningful offline evaluation, export a time-bounded, consent-filtered snapshot, rank only against earlier events, then measure held-out saves or bids and category coverage; do not treat the current served/open counters as a relevance benchmark.

## Local MLflow registry

Run these PowerShell commands at the repository root. Keep the tracking database and artifacts private on this machine.

    python -m venv build/mlflow-env
    .\build\mlflow-env\Scripts\python.exe -m pip install -r backend/requirements-registry.txt
    $env:PYTHONPATH = "backend"
    .\build\mlflow-env\Scripts\python.exe -m crowd.registry
    .\build\mlflow-env\Scripts\python.exe -m crowd.registry --export-version 1

The CLI stores SQLite tracking metadata and model artifacts under build/registry. It records synthetic holdout mean absolute errors in rupees by category, tags the weight artifact with its SHA-256 digest and sets the candidate alias. The export command verifies that digest and writes a separate demo_weights.py for inspection. Choose the desired version number to reproduce a past candidate. Promotion requires reviewing and replacing the demo weights in source and rebuilding the API. No automatic promotion occurs. The moderator panel displays the bundled demo errors, independent of new candidate runs.
