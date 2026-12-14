# CROWD auction load and recovery testing

## How should I read these results?

[Compare the three recorded runs](https://crowd-sand.vercel.app/docs#results) · [Data snapshot](metrics.json) · [Test runner](../backend/perf/run_auction_load.py)

![Retry counts and time to acceptance for three local workloads](diagrams/contention.svg)

| Recorded local run | Buyers | Lots | Request limit | Accepted | Conflict retries | Median | p95 | Final errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 11 Dec 2026 | 40 | 1 | 40 | 40 | 759 | 15.79 s | 21.02 s | 0 |
| 11 Dec 2026 | 100 | 10 | 50 | 100 | 348 | 9.58 s | 15.15 s | 0 |
| 14 Dec 2026 | 100 | 10 | 20 | 100 | 136 | 23.62 s | 43.93 s | 0 |

Request limit means the maximum number in flight. Each accepted buyer may have retried several times. The client timer starts before the concurrency gate, so it includes waiting for a slot, API time and retries. The p95 value describes how long it took 95% of buyers to receive an accepted result.

The table summarizes the three saved successful reports. A later rate-limited attempt is discussed below. Failed runs exit before the runner saves a JSON report. The runs used different conditions, so comparing their durations cannot establish the effect of concurrency alone.

The machine-readable snapshot omits generated IDs and connection details. For each workload the runner verified rising accepted bids, matching prices and matching leaders. CI counts are a separate dated snapshot. Each suite links to the corresponding GitHub run.

## GitHub-hosted isolated reference run

The manual [GitHub Actions run](https://github.com/0xMudit/CROWD/actions/runs/49242200716) exercised 100 synthetic bidders across 10 auctions with at most 20 in-flight bid requests. It accepted **100 bids**, recorded **133 conflict retries** and **zero errors** in 1.752 seconds. Observed accepted-bid throughput was 57.08/sec; p50 was 1.004 seconds and p95 was 1.730 seconds. All 10 auction leader and price invariants held. Download the run's `auction-load-report` artifact for the machine-readable result.

This is one run on GitHub's shared `ubuntu-latest` runner. Treat its latency and throughput as a reproducibility example, not a capacity promise or a comparison with the local Windows runs above. Repeat the workflow with the same workload before comparing changes.

## Local contention check

One run on 14 December 2026 used 100 synthetic buyers, 10 auctions and a maximum of 20 in-flight HTTP requests. The runner recorded **100 accepted bids, 136 conflict retries and zero final errors** in 46.074 seconds. Across all 10 auctions, accepted prices increased strictly and each recorded leader and price matched the highest accepted bid. The reported p95 was 43.93 seconds under concurrent local builds. This is a correctness check under resource contention. It does not establish production throughput or Vercel capacity.

All simulated buyers share the loopback IP. A first run with 50 in-flight requests hit HTTP 429 responses at the normal 60 bids per minute limit. The isolated Compose file now sets a test-only limit of 5,000 per minute. The follow-up run used fewer in-flight requests as well. The application defaults and hosted service are unchanged.

To repeat the second workload after the setup below, run

    python backend/perf/run_auction_load.py --users 100 --auctions 10 --concurrency 20

## Repeat on GitHub Actions

Run the manual [Isolated auction load run](../.github/workflows/auction-load.yml) workflow from the `main` branch. Set the bidder count, number of auctions and in-flight request limit. It builds the dedicated `compose.perf.yaml` topology, runs the same local-only safety-checked harness, verifies price/leader invariants, uploads the JSON report for 30 days and removes the isolated database volume. It never targets the Vercel site or production database. The hosted runner is shared infrastructure, so its latency and throughput are comparable only with runs using the same runner class and workload.

## Isolated topology

compose.perf.yaml creates a separate PostgreSQL 17 database named crowd_perf on host port 55432, an API on 18000, and a standalone settlement worker. It has its own Compose project and named volume; it does not mount or connect to the normal CROWD database. The load runner refuses remote hosts and refuses a database whose name is not exactly crowd_perf.

Start the isolated stack from the repository root:

    docker compose -f compose.perf.yaml up -d --build
    docker compose -f compose.perf.yaml ps

Set the same local connection and signing values for the host-side runner:

    pip install -e '.[dev]'
    $env:APP_ENV = "performance"
    $env:DATABASE_URL = "postgresql+psycopg://crowd_perf:crowd_perf_only_local@localhost:55432/crowd_perf"
    $env:JWT_SECRET = "crowd_perf_jwt_secret_only_for_local_tests_123456789"
    $env:PAYMENT_WEBHOOK_SECRET = "crowd_perf_payment_secret_only_for_local_tests"
    python backend/perf/run_auction_load.py --users 100 --auctions 10 --concurrency 50

The runner creates uniquely tagged verified bidders and active auctions, distributes concurrent bid attempts across those auctions, retries contention from the API's X-Minimum-Bid-Paise response, and reuses an idempotency key after transport timeouts. It verifies strictly increasing bids, that the auction's current bid equals the highest accepted bid, and that the leader matches that bid. It removes only the synthetic records it created. Reports print to the terminal and are saved under ignored performance/results/.

Scale gradually. Use --users 20 --auctions 4 --concurrency 10 first, then increase each value. The script caps users, auctions, and concurrency. It records wall-clock elapsed time, accepted bids per second, per-bid p50/p95/p99/max latency, retries, errors, and invariant results. Do not treat a laptop or shared CI runner as a production capacity result.

## Failure and correctness coverage

Automated tests that can be run without AWS credentials:

- test_bid_row_lock_allows_only_one_concurrent_minimum_bid races bids against one auction and checks that the row lock accepts only a valid winner.
- test_due_auction_creates_one_order_and_rolls_over_unpaid_winners checks repeat settlement and next-bidder behavior.
- test_webhook_signature_order_total_and_fulfilment_are_checked exercises signed payment and carrier callbacks, replay handling, and invalid order transitions.
- test_cashfree_checkout_is_idempotent_and_signed_success_pays_order exercises provider payment replay and immutable checkout state.
- test_transient_send_failure_schedules_retry_and_stores_no_exception_text, test_exhausted_publish_attempt_becomes_visible_dead_letter, and test_queue_outage_recovers_after_backoff_and_publishes_same_event cover SQS send failures, redaction, retry scheduling, dead letters, and recovery.
- test_standalone_worker_ticks_records_progress_and_shuts_down and test_worker_retries_after_tick_failure_and_records_redacted_error cover settlement worker restart/shutdown behavior.

The integration suite disables the API-embedded settlement worker while each test explicitly invokes settlement. This avoids a background worker racing tests that backdate auction deadlines.

Run a database restart exercise only against this isolated Compose project:

    docker compose -f compose.perf.yaml stop perf-postgres
    Invoke-RestMethod http://localhost:18000/health/live
    docker compose -f compose.perf.yaml start perf-postgres
    docker compose -f compose.perf.yaml exec perf-api alembic current

In the recorded restart exercise, /health/live returned 200 while /health/ready returned 500 with Postgres stopped. After restart, SELECT 1 succeeded, Alembic reported 0011_notification_delivery (head), and the worker heartbeat returned with zero consecutive failures. Restart the standalone worker independently with docker compose -f compose.perf.yaml restart perf-worker, then inspect its fresh worker_heartbeats row. To remove the isolated test database and all its synthetic data, stop the stack and remove only its dedicated volume with docker compose -f compose.perf.yaml down -v.

## Interpreting results

Concurrent bids on one auction serialize on that auction's PostgreSQL row lock, so their latency rises as contention grows. Bids spread across different auctions can proceed in parallel until API worker, database connection pool, CPU, or storage capacity becomes the limiting resource. The script reports observed numbers, but it does not claim a universal requests-per-second target. Capture CPU/memory, database connection count, and Postgres lock wait data alongside the report when comparing machines or configuration changes.

### Local reference run

On 11 December 2026, the isolated Windows/Docker Desktop stack completed two local runs. These are smoke-scale observations, not a production SLO or capacity promise:

| Bidders | Auctions | Concurrency | Accepted bids/sec | p50 latency | p95 latency | p99 latency | Conflict retries | Errors |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 100 | 10 | 50 | 6.21 | 9.58 s | 15.15 s | 15.22 s | 348 | 0 |
| 40 | 1 | 40 | 1.82 | 15.79 s | 21.02 s | 21.25 s | 759 | 0 |

Both runs accepted every requested bid and all per-auction invariants passed. The single-auction case had much higher contention and more minimum-bid retries; this points to the intentional per-auction row lock and retry loop as the dominant observed cost at these small loads. Host CPU, disk latency, database lock wait, and connection-pool metrics were not captured, so this does not isolate the database lock from client retry amplification. Run the harness on a production-like host with those metrics before setting a capacity target.

For production estimates, repeat with production-like hardware and sanitized data, keep the same database version and pool settings, and increase load in controlled steps. Never aim the harness or restart procedure at staging or production. SQS outage testing here uses an injected AWS SDK failure in the publisher test; deployed queue IAM, redrive policy, provider throttling, and real-device push delivery still need an environment-specific operational exercise.
