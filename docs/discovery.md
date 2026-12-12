# CROWD discovery and pricing

## Try the private beta

Sign in on port 8088 and select **Enable account picks** under **Across your devices**. Open a live lot owned by another seller and return to Discover. Save another lot or place a practice bid. Open the same account on mobile to see the updated picks. Choose **Turn off & delete history** to clear account personalization. The session spotlight has a separate control. Public guest mode has only the session spotlight and similar auctions.

A verified seller can enter a category, condition and starting price in Sell and choose **Estimate closing price**. The advisory estimate never changes the starting price, reserve, bid minimum or winner. Local estimates use synthetic examples from ₹200 to ₹75,000 and assume a sale. They do not measure real demand.

## Data flow

- PUT /v1/discovery/preferences with an enabled boolean manages per-account opt-in. Turning it off deletes the signal rows and consent. Business records such as orders, bids and the watchlist remain. Privacy export and approved account erasure include discovery data.
- POST /v1/discovery/views/{auction_id} records signed-in views. Successful saves, unsaves and accepted bids supply additional signals. Only the user ID, lot ID, event kind and timestamp are used. Replays are skipped. Repeated views within six hours do not increase weight.
- GET /v1/discovery/picks uses up to 200 recent signals within 30 days. A new signal prunes expired and excess rows. Inactive accounts may retain older unused rows until the next event, withdrawal or erasure. No background purge is configured.
- GET /v1/discovery/similar/{auction_id} compares live lots in the same category. Both rankings use normalized title tokens, category, condition and starting price bands. Account ranking uses Rocchio relevance feedback with a seven-day half-life. A bid weighs 5, a save 3, a view 1 and removal replaces a save with −2. Up to six results come from the next 500 eligible lots by closing time. Cold starts use closing time. The main list keeps its own order.
- POST /v1/discovery/forecast is restricted to verified sellers. Outside development, forecasts require simulated checkout to be off and at least 30 comparable delivered orders. The model uses at most 300 recent same-category orders within a factor of three of the start price. Fit and prediction use paise and the item price excluding fees. Keep production and demo databases separate.

## Reproduce the demo

From the repository root install the practice extra and run the following commands.

    python -m pip install -e ".[practice]"
    python -m crowd.train_demo --seed 42

The generator writes sales.jsonl, events.jsonl and demo_weights.py under build/discovery-demo. These files never enter the marketplace database. Events are test fixtures. Per-category regressions predict log closing-price uplift using the start price and condition. Each uses 96 generated training sales and 24 holdout sales. The CLI prints synthetic holdout mean absolute error in paise. Review the generated parameters before copying demo_weights.py to backend/crowd. Evaluate against a time-separated real dataset before relying on the forecasts. Recommendation quality has not been measured with real users.
