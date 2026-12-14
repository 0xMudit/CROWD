import hashlib
import hmac
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from crowd.config import settings
from crowd.database import SessionLocal, engine
from crowd.main import app
from crowd.models import (
    Auction,
    AuctionStatus,
    Bid,
    KycProviderEvent,
    Order,
    OrderStatus,
    SellerReview,
    SellerReviewReport,
    SellerVerification,
    User,
    UserEvent,
    VerificationChallenge,
    now_utc,
)
from crowd.security import hash_password
from crowd.seed_demo import DEMO_PASSWORD, seed_demo_data
from crowd.services import bid_increment_paise
from fastapi.testclient import TestClient
from sqlalchemy import text


@pytest.fixture(scope="module")
def client():
    # Integration tests invoke settlement explicitly; an embedded worker races tests that
    # backdate auction/order deadlines and makes the expected winner nondeterministic.
    enabled_before = settings.settlement_worker_enabled
    settings.settlement_worker_enabled = False
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        settings.settlement_worker_enabled = enabled_before


@pytest.fixture(autouse=True)
def clean_database():
    # Integration tests target PostgreSQL so row locks and constraints match production.
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE TABLE worker_heartbeats, seller_review_reports, seller_reviews, kyc_provider_events, seller_verifications, verification_challenges, payment_intents, payment_events, order_claims, orders, bids, watchlist, idempotency_records, outbox_events, audit_logs, auctions, users RESTART IDENTITY CASCADE"
            )
        )
    settings.allow_dev_verification_codes = True
    settings.okyc_secret_key = None
    settings.okyc_workflow_id = None
    settings.okyc_webhook_secret = None
    yield


def register(client, email, name="Crowd Member"):
    phone_e164 = f"+916{uuid.uuid4().int % 1_000_000_000:09d}"
    response = client.post(
        "/v1/auth/register",
        json={
            "email": email,
            "phone_e164": phone_e164,
            "password": "crowd-test-password-123",
            "display_name": name,
        },
    )
    assert response.status_code == 202, response.text
    verification = response.json()
    for channel in ("email", "phone"):
        confirmed = client.post(
            "/v1/auth/verification/confirm",
            json={
                "verification_session": verification["verification_session"],
                "channel": channel,
                "code": verification["dev_codes"][channel],
            },
        )
        assert confirmed.status_code == 200, confirmed.text
    token = client.post(
        "/v1/auth/token", json={"email": email, "password": "crowd-test-password-123"}
    )
    assert token.status_code == 200, token.text
    headers = {"Authorization": f"Bearer {token.json()['access_token']}"}
    user = client.get("/v1/me", headers=headers)
    assert user.status_code == 200, user.text
    return user.json(), headers


def create_delivered_order(client):
    seller, seller_headers = register(client, "reputation-seller@example.com", "Reputation Seller")
    buyer, buyer_headers = register(client, "reputation-buyer@example.com", "Reputation Buyer")
    moderator, moderator_headers = register(client, "reputation-mod@example.com", "Reputation Mod")
    reporters = [register(client, f"reputation-reporter-{i}@example.com")[1] for i in range(2)]
    client.post(
        "/v1/seller/verification/demo",
        headers=seller_headers,
        json={"pan": "ABCDE1234F"},
    )
    now = now_utc()
    with SessionLocal.begin() as db:
        auction = Auction(
            seller_id=uuid.UUID(seller["id"]),
            title="Delivered camera",
            description="A camera used for seller reputation testing.",
            category="collectibles",
            condition="good",
            image_urls=["https://example.com/camera.jpg"],
            city="Mumbai",
            pincode="400001",
            starting_price_paise=100_000,
            status=AuctionStatus.ENDED,
            start_at=now - timedelta(days=2),
            end_at=now - timedelta(days=1),
        )
        db.add(auction)
        db.flush()
        order = Order(
            auction_id=auction.id,
            buyer_id=uuid.UUID(buyer["id"]),
            seller_id=uuid.UUID(seller["id"]),
            total_paise=100_000,
            status=OrderStatus.DELIVERED,
            payment_deadline=now,
        )
        db.add(order)
        db.flush()
        order_id = str(order.id)
        db.get(User, uuid.UUID(moderator["id"])).is_moderator = True
    return (
        seller,
        buyer,
        moderator,
        order_id,
        buyer_headers,
        moderator_headers,
        seller_headers,
        reporters,
    )


def create_auction(client, headers, end_delta=timedelta(hours=2), reserve=None):
    client.post("/v1/seller/verification/demo", headers=headers, json={"pan": "ABCDE1234F"})
    now = datetime.now(UTC)
    payload = {
        "title": "Vintage camera from Chennai",
        "description": "A carefully preserved camera with its original lens and case.",
        "category": "collectibles",
        "condition": "collectible",
        "image_urls": ["https://example.com/camera.jpg"],
        "city": "Chennai",
        "pincode": "600001",
        "starting_price_paise": 2500000,
        "reserve_price_paise": reserve,
        "start_at": now.isoformat(),
        "end_at": (now + end_delta).isoformat(),
    }
    created = client.post("/v1/auctions", headers=headers, json=payload)
    assert created.status_code == 201, created.text
    auction_id = created.json()["id"]
    published = client.post(f"/v1/auctions/{auction_id}/publish", headers=headers)
    assert published.status_code == 200, published.text
    return auction_id


def test_seller_kyc_session_callback_signature_dedupe_and_state(client, monkeypatch):
    from crowd.seller_kyc import KycSession, OkycProvider

    settings.okyc_secret_key = "sk_test_crowd_test_key"
    settings.okyc_workflow_id = "workflow_test"
    settings.okyc_webhook_secret = "w" * 40
    _user, headers = register(client, "seller-kyc@example.com", "KYC Seller")
    monkeypatch.setattr(
        OkycProvider,
        "create_session",
        lambda self, user_id, email, phone, retry: KycSession(
            "ses_seller_1",
            "created",
            "https://verify.okyc.stream/s/ses_seller_1#token",
            "2027-01-02T00:00:00Z",
        ),
    )
    started = client.post("/v1/seller/verification/session", headers=headers)
    assert started.status_code == 200, started.text
    assert started.headers["cache-control"] == "no-store"
    assert started.json()["session_url"].startswith("https://")
    monkeypatch.setattr(
        OkycProvider,
        "resume_session",
        lambda self, session_id: "https://verify.okyc.stream/resumed#token",
    )
    resumed = client.post("/v1/seller/verification/session", headers=headers)
    assert resumed.status_code == 200
    assert resumed.json()["session_url"].endswith("#token")
    with SessionLocal() as db:
        assert db.query(SellerVerification).one().retry_count == 1
    assert client.get("/v1/seller/verification", headers=headers).json()["status"] == "pending"

    monkeypatch.setattr(
        OkycProvider,
        "get_session",
        lambda self, session_id: {
            "id": session_id,
            "status": "approved",
            "decision": {"reason_code": "passed"},
        },
    )
    raw = json.dumps(
        {
            "id": "evt_seller_1",
            "type": "session.approved",
            "data": {"object": {"id": "ses_seller_1"}},
        }
    ).encode()
    timestamp = str(int(time.time()))
    signature = hmac.new(
        settings.okyc_webhook_secret.encode(), timestamp.encode() + b"." + raw, hashlib.sha256
    ).hexdigest()
    denied = client.post(
        "/v1/webhooks/kyc", content=raw, headers={"OKYC-Signature": f"t={timestamp},v1=bad"}
    )
    assert denied.status_code == 401
    accepted = client.post(
        "/v1/webhooks/kyc", content=raw, headers={"OKYC-Signature": f"t={timestamp},v1={signature}"}
    )
    assert accepted.status_code == 200, accepted.text
    duplicate = client.post(
        "/v1/webhooks/kyc", content=raw, headers={"OKYC-Signature": f"t={timestamp},v1={signature}"}
    )
    assert duplicate.status_code == 200 and duplicate.json()["duplicate"] is True
    assert client.get("/v1/me", headers=headers).json()["is_seller_verified"] is True
    monkeypatch.setattr(
        OkycProvider,
        "get_session",
        lambda self, session_id: {"id": session_id, "status": "declined"},
    )
    later_raw = json.dumps(
        {
            "id": "evt_seller_late",
            "type": "session.declined",
            "data": {"object": {"id": "ses_seller_1"}},
        }
    ).encode()
    later_signature = hmac.new(
        settings.okyc_webhook_secret.encode(), timestamp.encode() + b"." + later_raw, hashlib.sha256
    ).hexdigest()
    later = client.post(
        "/v1/webhooks/kyc",
        content=later_raw,
        headers={"OKYC-Signature": f"t={timestamp},v1={later_signature}"},
    )
    assert later.status_code == 200
    assert client.get("/v1/seller/verification", headers=headers).json()["status"] == "verified"
    with SessionLocal() as db:
        assert db.query(KycProviderEvent).count() == 2
        record = db.query(SellerVerification).one()
        assert record.status == "verified" and record.reason_code == "passed"
        assert not hasattr(record, "pan")


def test_seller_kyc_provider_timeout_is_retryable_and_state_is_private(client, monkeypatch):
    from crowd.seller_kyc import KycProviderError, KycSession, OkycProvider

    settings.okyc_secret_key = "sk_test_crowd_test_key"
    settings.okyc_workflow_id = "workflow_test"
    settings.okyc_webhook_secret = "w" * 40
    _, headers = register(client, "seller-timeout@example.com", "Timeout Seller")

    def fail(self, user_id, email, phone, retry):
        raise KycProviderError("network failed")

    monkeypatch.setattr(OkycProvider, "create_session", fail)
    response = client.post("/v1/seller/verification/session", headers=headers)
    assert response.status_code == 503
    assert (
        response.json()["error"]["message"]
        == "Seller verification is temporarily unavailable; retry later"
    )
    with SessionLocal() as db:
        record = db.query(SellerVerification).one()
        assert record.status == "provider_timeout"
        assert record.retry_count == 1
        assert record.provider_session_id is None
        record.requested_at = now_utc() - timedelta(seconds=61)
        db.commit()
    calls = []
    monkeypatch.setattr(
        OkycProvider,
        "create_session",
        lambda self, user_id, email, phone, retry: (
            calls.append(retry)
            or KycSession("ses_retry_1", "created", "https://verify.okyc.stream/retry", None)
        ),
    )
    retried = client.post("/v1/seller/verification/session", headers=headers)
    assert retried.status_code == 200
    assert calls == [0]  # A timed-out request reuses its provider idempotency key.


@pytest.mark.parametrize(
    ("provider_status", "expected"),
    [
        ("created", "pending"),
        ("processing", "pending"),
        ("approved", "verified"),
        ("declined", "rejected"),
        ("expired", "expired"),
        ("cancelled", "expired"),
        ("review", "manual_review"),
        ("resubmission_requested", "manual_review"),
    ],
)
def test_provider_kyc_statuses_are_normalized(provider_status, expected):
    from crowd.seller_kyc import normalized_provider_status

    assert normalized_provider_status({"status": provider_status}) == (expected, None)


def test_demo_seller_verification_is_hidden_outside_development(client, monkeypatch):
    _, headers = register(client, "seller-demo-guard@example.com", "Demo Guard")
    monkeypatch.setattr(settings, "app_env", "production")
    response = client.post(
        "/v1/seller/verification/demo", headers=headers, json={"pan": "ABCDE1234F"}
    )
    assert response.status_code == 404


def test_expired_seller_session_can_be_retried(client):
    _, headers = register(client, "seller-expired@example.com", "Expired Seller")
    with SessionLocal.begin() as db:
        user = db.query(User).filter_by(email="seller-expired@example.com").one()
        db.add(
            SellerVerification(
                user_id=user.id,
                provider="okyc",
                provider_session_id="ses_old_expired",
                status="pending",
                retry_count=1,
                requested_at=now_utc() - timedelta(days=2),
                expires_at=now_utc() - timedelta(seconds=1),
            )
        )
    status = client.get("/v1/seller/verification", headers=headers)
    assert status.status_code == 200
    assert status.json()["status"] == "expired"


def test_seller_reputation_requires_delivery_and_moderation_and_hides_reported_reviews(client):
    (
        seller,
        _buyer,
        _moderator,
        order_id,
        buyer_headers,
        moderator_headers,
        seller_headers,
        reporters,
    ) = create_delivered_order(client)
    with SessionLocal() as db:
        assert db.query(SellerReview).count() == 0
    profile_url = f"/v1/sellers/{seller['id']}"
    profile = client.get(profile_url)
    assert profile.status_code == 200
    assert profile.json()["completed_sales_count"] == 1
    assert profile.json()["is_seller_verified"] is True
    assert "email" not in profile.json() and "phone_e164" not in profile.json()

    wrong_buyer = client.post(
        f"/v1/orders/{order_id}/seller-review",
        headers=seller_headers,
        json={"rating": 5, "review_text": "Great seller"},
    )
    assert wrong_buyer.status_code == 403
    with SessionLocal.begin() as db:
        db.get(Order, uuid.UUID(order_id)).status = OrderStatus.SHIPPED
    premature = client.post(
        f"/v1/orders/{order_id}/seller-review",
        headers=buyer_headers,
        json={"rating": 4, "review_text": "The package arrived."},
    )
    assert premature.status_code == 409
    with SessionLocal.begin() as db:
        db.get(Order, uuid.UUID(order_id)).status = OrderStatus.DELIVERED
    private_contact = client.post(
        f"/v1/orders/{order_id}/seller-review",
        headers=buyer_headers,
        json={"rating": 4, "review_text": "Email me at seller@example.com"},
    )
    assert private_contact.status_code == 422
    submitted = client.post(
        f"/v1/orders/{order_id}/seller-review",
        headers=buyer_headers,
        json={"rating": 5, "review_text": "Careful packaging and quick dispatch."},
    )
    assert submitted.status_code == 201, submitted.text
    assert submitted.json()["status"] == "pending"
    assert client.get(profile_url).json()["rating_count"] == 0
    duplicate = client.post(
        f"/v1/orders/{order_id}/seller-review",
        headers=buyer_headers,
        json={"rating": 2, "review_text": "A second rating"},
    )
    assert duplicate.status_code == 409
    assert client.get("/v1/moderation/seller-reviews", headers=buyer_headers).status_code == 403

    queued = client.get("/v1/moderation/seller-reviews", headers=moderator_headers)
    assert queued.status_code == 200
    assert len(queued.json()["items"]) == 1
    review_id = queued.json()["items"][0]["id"]
    published = client.post(
        f"/v1/moderation/seller-reviews/{review_id}/decision",
        headers=moderator_headers,
        json={"status": "published"},
    )
    assert published.status_code == 200
    public_profile = client.get(profile_url).json()
    assert public_profile["rating_count"] == 1
    assert public_profile["average_rating"] == 5.0
    public_review = public_profile["reviews"][0]
    assert public_review["reviewer_label"] == "Verified buyer"
    assert "buyer_id" not in public_review and "order_id" not in public_review

    reporter_headers = [seller_headers, *reporters]
    for index, headers in enumerate(reporter_headers):
        report = client.post(
            f"/v1/seller-reviews/{review_id}/reports",
            headers=headers,
            json={"reason_code": "privacy", "details": "Contains inappropriate information."},
        )
        assert report.status_code == 201, report.text
        assert report.json()["review_hidden_for_moderation"] is (index == 2)
    assert client.get(profile_url).json()["rating_count"] == 0
    open_reports = client.get(
        "/v1/moderation/seller-review-reports", headers=moderator_headers
    ).json()["items"]
    assert len(open_reports) == 3
    for report in open_reports:
        resolved = client.post(
            f"/v1/moderation/seller-review-reports/{report['id']}/decision",
            headers=moderator_headers,
            json={"status": "dismissed"},
        )
        assert resolved.status_code == 200
    restored = client.post(
        f"/v1/moderation/seller-reviews/{review_id}/decision",
        headers=moderator_headers,
        json={"status": "published"},
    )
    assert restored.status_code == 200
    assert client.get(profile_url).json()["rating_count"] == 1
    with SessionLocal() as db:
        assert db.query(SellerReview).one().status == "published"
        assert db.query(SellerReviewReport).count() == 3


def test_bid_increments_change_at_documented_price_bands():
    assert bid_increment_paise(1) == 10_000
    assert bid_increment_paise(999_999) == 10_000
    assert bid_increment_paise(1_000_000) == 50_000
    assert bid_increment_paise(9_999_999) == 50_000
    assert bid_increment_paise(10_000_000) == 100_000
    assert bid_increment_paise(100_000_000) == 500_000


def test_demo_seed_is_repeatable_and_production_guarded(client, monkeypatch):
    register(client, "unrelated@example.com", "Unrelated member")
    with SessionLocal.begin() as db:
        seed_demo_data(db)
    with SessionLocal.begin() as db:
        seed_demo_data(db)

    with SessionLocal() as db:
        assert db.query(User).count() == 4
        assert db.query(Auction).count() == 6
        assert db.query(Bid).count() == 7

    login = client.post(
        "/v1/auth/token",
        json={"email": "buyer@crowd.example.com", "password": DEMO_PASSWORD},
    )
    assert login.status_code == 200, login.text

    monkeypatch.setattr(settings, "app_env", "production")
    with SessionLocal.begin() as db, pytest.raises(RuntimeError, match="development"):
        seed_demo_data(db)


def test_contact_verification_gates_login_and_consumes_codes_once(client):
    phone = "+916123456789"
    registered = client.post(
        "/v1/auth/register",
        json={
            "email": "verify-flow@example.com",
            "phone_e164": phone,
            "password": "crowd-test-password-123",
            "display_name": "Verify Flow",
        },
    )
    assert registered.status_code == 202
    session_id = registered.json()["verification_session"]
    codes = registered.json()["dev_codes"]
    assert (
        client.post(
            "/v1/auth/token",
            json={"email": "verify-flow@example.com", "password": "crowd-test-password-123"},
        ).status_code
        == 403
    )

    email = client.post(
        "/v1/auth/verification/confirm",
        json={"verification_session": session_id, "channel": "email", "code": codes["email"]},
    )
    assert email.status_code == 200
    assert email.json()["email_verified"] is True
    assert email.json()["phone_verified"] is False
    assert "access_token" not in email.json()
    assert (
        client.post(
            "/v1/auth/verification/confirm",
            json={"verification_session": session_id, "channel": "email", "code": codes["email"]},
        ).status_code
        == 400
    )

    phone_result = client.post(
        "/v1/auth/verification/confirm",
        json={"verification_session": session_id, "channel": "phone", "code": codes["phone"]},
    )
    assert phone_result.status_code == 200
    assert phone_result.json()["complete"] is True
    assert phone_result.json()["access_token"]
    assert (
        client.post(
            "/v1/auth/verification/confirm",
            json={"verification_session": session_id, "channel": "phone", "code": codes["phone"]},
        ).status_code
        == 400
    )


def test_contact_verification_wrong_attempt_expiry_and_resend_limits(client):
    phone = "+916987654321"
    registered = client.post(
        "/v1/auth/register",
        json={
            "email": "verify-limits@example.com",
            "phone_e164": phone,
            "password": "crowd-test-password-123",
            "display_name": "Verify Limits",
        },
    ).json()
    session_id = registered["verification_session"]
    for _ in range(5):
        wrong = client.post(
            "/v1/auth/verification/confirm",
            json={
                "verification_session": session_id,
                "channel": "email",
                "code": "000000" if registered["dev_codes"]["email"] != "000000" else "999999",
            },
        )
        assert wrong.status_code == 400
    assert (
        client.post(
            "/v1/auth/verification/confirm",
            json={
                "verification_session": session_id,
                "channel": "email",
                "code": registered["dev_codes"]["email"],
            },
        ).status_code
        == 400
    )

    with SessionLocal.begin() as db:
        challenge = db.query(VerificationChallenge).filter_by(channel="phone").one()
        challenge.expires_at = now_utc() - timedelta(seconds=1)
    expired = client.post(
        "/v1/auth/verification/confirm",
        json={
            "verification_session": session_id,
            "channel": "phone",
            "code": registered["dev_codes"]["phone"],
        },
    )
    assert expired.status_code == 400

    resend = client.post(
        "/v1/auth/verification/resend",
        json={"email": "verify-limits@example.com", "phone_e164": phone},
    )
    unknown = client.post(
        "/v1/auth/verification/resend",
        json={"email": "unknown@example.com", "phone_e164": "+916111111111"},
    )
    assert resend.status_code == unknown.status_code == 202
    assert resend.json()["message"] == unknown.json()["message"]
    assert resend.json()["dev_codes"] is None


def test_duplicate_registration_and_provider_outage_are_non_enumerating(client, monkeypatch):
    from crowd.verification import VerificationProviderError

    def provider_down(*_args, **_kwargs):
        raise VerificationProviderError("provider unavailable")

    monkeypatch.setattr("crowd.main.deliver_code", provider_down)
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "verification_provider", "aws")
    monkeypatch.setattr(settings, "verification_code_secret", "p" * 48)
    payload = {
        "email": "provider-outage@example.com",
        "phone_e164": "+916555555555",
        "password": "crowd-test-password-123",
        "display_name": "Provider Outage",
    }
    first = client.post("/v1/auth/register", json=payload)
    duplicate = client.post("/v1/auth/register", json=payload)
    assert first.status_code == duplicate.status_code == 202
    assert first.json()["message"] == duplicate.json()["message"]
    assert first.json()["dev_codes"] is duplicate.json()["dev_codes"] is None
    assert client.get("/health/ready").status_code == 503


def test_legacy_account_adds_mobile_only_after_email_verification(client):
    with SessionLocal.begin() as db:
        db.add(
            User(
                email="legacy-account@example.com",
                password_hash=hash_password("crowd-test-password-123"),
                display_name="Legacy Account",
            )
        )
    phone = "+916333333333"
    email_challenge = client.post(
        "/v1/auth/verification/resend",
        json={"email": "legacy-account@example.com", "phone_e164": phone},
    ).json()
    with SessionLocal() as db:
        legacy = db.query(User).filter_by(email="legacy-account@example.com").one()
        assert legacy.phone_e164 is None
    assert set(email_challenge["dev_codes"]) == {"email"}

    email_verified = client.post(
        "/v1/auth/verification/confirm",
        json={
            "verification_session": email_challenge["verification_session"],
            "channel": "email",
            "code": email_challenge["dev_codes"]["email"],
        },
    )
    assert email_verified.status_code == 200
    assert email_verified.json()["complete"] is False

    phone_challenge = client.post(
        "/v1/auth/verification/resend",
        json={"email": "legacy-account@example.com", "phone_e164": phone},
    ).json()
    with SessionLocal() as db:
        legacy = db.query(User).filter_by(email="legacy-account@example.com").one()
        assert legacy.phone_e164 == phone
    assert set(phone_challenge["dev_codes"]) == {"phone"}
    complete = client.post(
        "/v1/auth/verification/confirm",
        json={
            "verification_session": phone_challenge["verification_session"],
            "channel": "phone",
            "code": phone_challenge["dev_codes"]["phone"],
        },
    )
    assert complete.status_code == 200
    assert complete.json()["complete"] is True


def test_auction_detail_exposes_seller_and_reserve_status_without_reserve_price(client):
    seller, seller_headers = register(client, "details-seller@example.com", "Details Seller")
    _, buyer_headers = register(client, "details-buyer@example.com", "Details Buyer")
    auction_id = create_auction(client, seller_headers, reserve=3_000_000)

    detail = client.get(f"/v1/auctions/{auction_id}", headers=buyer_headers)

    assert detail.status_code == 200
    assert detail.json()["seller_display_name"] == seller["display_name"]
    assert detail.json()["reserve_status"] == "not_met"
    assert "reserve_price_paise" not in detail.json()


def test_watchlist_is_idempotent_and_activity_keeps_cancelled_auction_state(client):
    _, seller_headers = register(client, "activity-seller@example.com", "Seller")
    _, buyer_headers = register(client, "activity-buyer@example.com", "Buyer")
    auction_id = create_auction(client, seller_headers)
    cancelled_auction_id = create_auction(client, seller_headers)
    watch_url = f"/v1/auctions/{cancelled_auction_id}/watchlist"

    assert client.put(watch_url, headers=buyer_headers).json()["watching"] is True
    assert client.put(watch_url, headers=buyer_headers).json()["watching"] is True
    watched = client.get("/v1/me/watchlist", headers=buyer_headers)
    assert len(watched.json()["items"]) == 1
    bid = client.post(
        f"/v1/auctions/{auction_id}/bids",
        headers={**buyer_headers, "Idempotency-Key": "activity-bid"},
        json={"amount_paise": 2_500_000},
    )
    assert bid.status_code == 201
    activity = client.get("/v1/me/bids", headers=buyer_headers).json()["items"][0]
    assert activity["amount_paise"] == 2_500_000
    assert activity["current_bid_paise"] == 2_500_000
    assert activity["auction_status"] == "active"

    assert (
        client.post(
            f"/v1/auctions/{cancelled_auction_id}/cancel", headers=seller_headers
        ).status_code
        == 200
    )
    cancelled = client.get("/v1/me/watchlist", headers=buyer_headers).json()["items"][0]
    assert cancelled["status"] == "cancelled"
    assert client.delete(watch_url, headers=buyer_headers).json()["watching"] is False
    assert client.delete(watch_url, headers=buyer_headers).json()["watching"] is False
    assert client.get("/v1/me/watchlist", headers=buyer_headers).json()["items"] == []


def test_seller_can_correct_full_draft_and_publish_only_after_server_validation(client):
    _, seller_headers = register(client, "draft-seller@example.com", "Draft Seller")
    client.post("/v1/seller/verification/demo", headers=seller_headers, json={"pan": "AAAAA0000A"})
    now = datetime.now(UTC)
    payload = {
        "title": "Draft camera for sale",
        "description": "A clean camera draft with detailed notes.",
        "category": "collectibles",
        "condition": "good",
        "image_urls": ["https://example.com/one.jpg"],
        "city": "Delhi",
        "pincode": "110001",
        "starting_price_paise": 100000,
        "start_at": (now + timedelta(hours=2)).isoformat(),
        "end_at": (now + timedelta(hours=4)).isoformat(),
    }
    created = client.post("/v1/auctions", headers=seller_headers, json=payload)
    assert created.status_code == 201, created.text
    auction_id = created.json()["id"]
    edited = client.patch(
        f"/v1/auctions/{auction_id}",
        headers=seller_headers,
        json={
            "image_urls": ["https://example.com/two.jpg"],
            "city": "Mumbai",
            "pincode": "400001",
            "reserve_price_paise": 200000,
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["image_urls"] == ["https://example.com/two.jpg"]
    assert edited.json()["city"] == "Mumbai"

    bad_image = client.patch(
        f"/v1/auctions/{auction_id}",
        headers=seller_headers,
        json={"image_urls": ["http://example.com/unsafe.jpg"]},
    )
    assert bad_image.status_code == 422
    bad_reserve = client.patch(
        f"/v1/auctions/{auction_id}", headers=seller_headers, json={"reserve_price_paise": 50000}
    )
    assert bad_reserve.status_code == 422
    short_duration = client.patch(
        f"/v1/auctions/{auction_id}",
        headers=seller_headers,
        json={"end_at": (now + timedelta(hours=2, minutes=30)).isoformat()},
    )
    assert short_duration.status_code == 422
    published = client.post(f"/v1/auctions/{auction_id}/publish", headers=seller_headers)
    assert published.status_code == 200, published.text
    assert published.json()["status"] == "active"


def test_seller_auction_list_is_scoped_to_owner_and_preserves_draft_fields(client):
    _, seller_headers = register(client, "studio-seller@example.com", "Studio Seller")
    _, other_headers = register(client, "studio-other@example.com", "Other Seller")
    active_id = create_auction(client, seller_headers)
    other_active_id = create_auction(client, other_headers)
    now = datetime.now(UTC)
    draft = client.post(
        "/v1/auctions",
        headers=seller_headers,
        json={
            "title": "Private draft from seller",
            "description": "Seller details stay available on the draft.",
            "category": "art",
            "condition": "good",
            "image_urls": ["https://example.com/art.jpg"],
            "city": "Jaipur",
            "pincode": "302001",
            "starting_price_paise": 100000,
            "reserve_price_paise": 150000,
            "start_at": (now + timedelta(hours=2)).isoformat(),
            "end_at": (now + timedelta(hours=5)).isoformat(),
        },
    )
    assert draft.status_code == 201, draft.text

    response = client.get("/v1/me/seller/auctions", headers=seller_headers)
    assert response.status_code == 200
    items = response.json()["items"]
    assert {item["id"] for item in items} == {active_id, draft.json()["id"]}
    draft_item = next(item for item in items if item["id"] == draft.json()["id"])
    assert draft_item["status"] == "draft"
    assert draft_item["reserve_price_paise"] == 150000
    assert draft_item["bid_count"] == 0

    forbidden_scope = client.get("/v1/me/seller/auctions", headers=other_headers)
    assert {item["id"] for item in forbidden_scope.json()["items"]} == {other_active_id}


def test_auth_normalizes_email_and_hides_duplicate_account(client):
    user, _ = register(client, "BIDDER@example.com")
    assert user["email"] == "bidder@example.com"
    with SessionLocal() as db:
        phone = db.query(User).filter_by(email="bidder@example.com").one().phone_e164
    duplicate = client.post(
        "/v1/auth/register",
        json={
            "email": "bidder@example.com",
            "phone_e164": phone,
            "password": "crowd-test-password-123",
            "display_name": "Second",
        },
    )
    assert duplicate.status_code == 202
    assert "after 60 seconds" in duplicate.json()["message"]


def test_indian_phone_and_pincode_are_validated(client):
    response = client.post(
        "/v1/auth/register",
        json={
            "email": "bad-pin@example.com",
            "password": "crowd-test-password-123",
            "display_name": "Member",
            "phone_e164": "+911234",
            "pincode": "000001",
        },
    )
    assert response.status_code == 422


def test_seller_ownership_and_verification_are_enforced(client):
    _seller, seller_headers = register(client, "seller@example.com", "Seller")
    _, other_headers = register(client, "other@example.com", "Other")
    body = {
        "title": "A vintage radio",
        "description": "An original restored radio in working condition.",
        "category": "electronics",
        "condition": "good",
        "image_urls": ["https://example.com/radio.jpg"],
        "city": "Pune",
        "pincode": "411001",
        "starting_price_paise": 500000,
        "end_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat(),
    }
    denied = client.post("/v1/auctions", headers=seller_headers, json=body)
    assert denied.status_code == 403
    client.post("/v1/seller/verification/demo", headers=seller_headers, json={"pan": "ABCDE1234F"})
    created = client.post("/v1/auctions", headers=seller_headers, json=body)
    assert created.status_code == 201
    other_edit = client.patch(
        f"/v1/auctions/{created.json()['id']}",
        headers=other_headers,
        json={"title": "Changed listing"},
    )
    assert other_edit.status_code == 403


def test_bid_minimum_idempotency_self_bid_and_extension(client):
    _, seller_headers = register(client, "seller@example.com", "Seller")
    _, buyer_headers = register(client, "buyer@example.com", "Buyer")
    auction_id = create_auction(client, seller_headers, end_delta=timedelta(hours=1))
    from crowd.database import SessionLocal
    from crowd.models import Auction

    with SessionLocal() as db:
        auction = db.get(Auction, uuid.UUID(auction_id))
        auction.end_at = datetime.now(UTC) + timedelta(seconds=70)
        db.commit()
    self_bid = client.post(
        f"/v1/auctions/{auction_id}/bids",
        headers={**seller_headers, "Idempotency-Key": "self"},
        json={"amount_paise": 2500000},
    )
    assert self_bid.status_code == 403
    low = client.post(
        f"/v1/auctions/{auction_id}/bids",
        headers={**buyer_headers, "Idempotency-Key": "low"},
        json={"amount_paise": 2499999},
    )
    assert low.status_code == 409
    headers = {**buyer_headers, "Idempotency-Key": "bid-one"}
    placed = client.post(
        f"/v1/auctions/{auction_id}/bids", headers=headers, json={"amount_paise": 2500000}
    )
    assert placed.status_code == 201, placed.text
    assert placed.json()["replayed"] is False
    assert placed.json()["extension_count"] == 1
    replay = client.post(
        f"/v1/auctions/{auction_id}/bids", headers=headers, json={"amount_paise": 2500000}
    )
    assert replay.status_code == 201
    assert replay.json()["bid_id"] == placed.json()["bid_id"]
    assert replay.json()["replayed"] is True
    mismatch = client.post(
        f"/v1/auctions/{auction_id}/bids", headers=headers, json={"amount_paise": 2550000}
    )
    assert mismatch.status_code == 409


def test_expired_auction_and_cancellation_with_bids_are_closed(client):
    _, seller_headers = register(client, "seller@example.com", "Seller")
    _, buyer_headers = register(client, "buyer@example.com", "Buyer")
    auction_id = create_auction(client, seller_headers)
    cancel = client.post(f"/v1/auctions/{auction_id}/cancel", headers=seller_headers)
    assert cancel.status_code == 200
    closed_bid = client.post(
        f"/v1/auctions/{auction_id}/bids",
        headers={**buyer_headers, "Idempotency-Key": "closed"},
        json={"amount_paise": 2500000},
    )
    assert closed_bid.status_code == 409


def test_bid_row_lock_allows_only_one_concurrent_minimum_bid(client):
    _, seller_headers = register(client, "seller@example.com", "Seller")
    _, first_headers = register(client, "first@example.com", "First")
    _, second_headers = register(client, "second@example.com", "Second")
    auction_id = create_auction(client, seller_headers)

    def submit(headers, key):
        return client.post(
            f"/v1/auctions/{auction_id}/bids",
            headers={**headers, "Idempotency-Key": key},
            json={"amount_paise": 2500000},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(
            pool.map(
                lambda args: submit(*args), [(first_headers, "race-a"), (second_headers, "race-b")]
            )
        )
    assert sorted(statuses) == [201, 409]


def test_due_auction_creates_one_order_and_rolls_over_unpaid_winners(client):
    from crowd.database import SessionLocal
    from crowd.models import Auction, Order, OrderStatus, now_utc
    from crowd.services import close_due_auctions, expire_unpaid_orders

    _seller, seller_headers = register(client, "seller@example.com", "Seller")
    first, first_headers = register(client, "first@example.com", "First")
    second, second_headers = register(client, "second@example.com", "Second")
    auction_id = create_auction(client, seller_headers)
    with SessionLocal() as db:
        db.get(Auction, uuid.UUID(auction_id)).shipping_paise = 50000
        db.commit()
    first_bid = client.post(
        f"/v1/auctions/{auction_id}/bids",
        headers={**first_headers, "Idempotency-Key": "first-bid"},
        json={"amount_paise": 2500000},
    )
    second_bid = client.post(
        f"/v1/auctions/{auction_id}/bids",
        headers={**second_headers, "Idempotency-Key": "second-bid"},
        json={"amount_paise": 2550000},
    )
    assert first_bid.status_code == second_bid.status_code == 201
    with SessionLocal() as db:
        auction = db.get(Auction, uuid.UUID(auction_id))
        auction.start_at = now_utc() - timedelta(hours=2)
        auction.end_at = now_utc() - timedelta(seconds=1)
        db.commit()
        assert close_due_auctions(db) == 1
        assert close_due_auctions(db) == 0
        order = db.query(Order).filter_by(auction_id=auction.id).one()
        assert order.buyer_id == uuid.UUID(second["id"])
        assert order.item_price_paise == 2550000
        assert order.shipping_paise == 50000
        assert order.total_paise == 2600000
        order_id = order.id
    no_address = client.get(f"/v1/orders/{order_id}/checkout-summary", headers=second_headers)
    assert no_address.status_code == 200
    assert no_address.json()["checkout_eligible"] is False
    assert no_address.json()["missing_shipping_fields"] == [
        "full_name",
        "phone_e164",
        "address",
        "city",
        "pincode",
    ]
    shipping = client.put(
        f"/v1/orders/{order_id}/shipping",
        headers=second_headers,
        json={
            "full_name": "Second Buyer",
            "phone_e164": "+919876543210",
            "address": "14 Market Road, Apt 3",
            "city": "Mumbai",
            "pincode": "400001",
        },
    )
    assert shipping.status_code == 200
    summary = client.get(f"/v1/orders/{order_id}/checkout-summary", headers=second_headers)
    assert summary.status_code == 200 and summary.json()["checkout_eligible"] is True
    assert summary.json()["breakdown"] == {
        "item_price_paise": 2550000,
        "shipping_paise": 50000,
        "platform_fee_paise": 0,
        "tax_paise": 0,
        "total_paise": 2600000,
    }
    assert summary.json()["currency"] == "INR"
    assert (
        client.get(f"/v1/orders/{order_id}/checkout-summary", headers=first_headers).status_code
        == 403
    )
    with SessionLocal() as db:
        order = db.get(Order, order_id)
        order.payment_deadline = now_utc() - timedelta(seconds=1)
        db.commit()
        assert expire_unpaid_orders(db) == 1
        db.refresh(order)
        assert order.buyer_id == uuid.UUID(first["id"])
        assert order.item_price_paise == 2500000
        assert order.shipping_paise == 50000
        assert order.total_paise == 2550000
        order.payment_deadline = now_utc() - timedelta(seconds=1)
        db.commit()
        assert expire_unpaid_orders(db) == 1
        db.refresh(order)
        assert order.status == OrderStatus.CANCELLED
        assert db.query(Order).filter_by(auction_id=auction.id).count() == 1


def test_reserve_not_met_creates_no_winner_order(client):
    from crowd.database import SessionLocal
    from crowd.models import Auction, Order, now_utc
    from crowd.services import close_due_auctions

    _, seller_headers = register(client, "seller@example.com", "Seller")
    _, buyer_headers = register(client, "buyer@example.com", "Buyer")
    auction_id = create_auction(client, seller_headers, reserve=3000000)
    bid = client.post(
        f"/v1/auctions/{auction_id}/bids",
        headers={**buyer_headers, "Idempotency-Key": "under-reserve"},
        json={"amount_paise": 2500000},
    )
    assert bid.status_code == 201
    with SessionLocal() as db:
        auction = db.get(Auction, uuid.UUID(auction_id))
        auction.start_at = now_utc() - timedelta(hours=2)
        auction.end_at = now_utc() - timedelta(seconds=1)
        db.commit()
        assert close_due_auctions(db) == 1
        assert db.query(Order).filter_by(auction_id=auction.id).count() == 0


def test_webhook_signature_order_total_and_fulfilment_are_checked(client, monkeypatch):
    import hashlib
    import hmac
    import json

    from crowd.config import settings
    from crowd.database import SessionLocal
    from crowd.models import Auction, AuctionStatus, Order, OrderStatus, now_utc

    monkeypatch.setattr(
        settings, "carrier_webhook_secret", "carrier-secret-that-is-at-least-32-bytes"
    )

    seller, seller_headers = register(client, "seller@example.com", "Seller")
    buyer, buyer_headers = register(client, "buyer@example.com", "Buyer")
    monkeypatch.setattr(settings, "app_env", "production")
    demo_in_production = client.post(
        f"/v1/orders/{uuid.uuid4()}/demo-payment-intent", headers=buyer_headers
    )
    assert demo_in_production.status_code == 404
    monkeypatch.setattr(settings, "app_env", "development")
    auction_id = create_auction(client, seller_headers)
    with SessionLocal() as db:
        auction = db.get(Auction, uuid.UUID(auction_id))
        auction.status = AuctionStatus.ENDED
        order = Order(
            id=uuid.uuid4(),
            auction_id=auction.id,
            buyer_id=uuid.UUID(buyer["id"]),
            seller_id=uuid.UUID(seller["id"]),
            total_paise=2500000,
            status=OrderStatus.AWAITING_PAYMENT,
            payment_deadline=now_utc() + timedelta(hours=1),
        )
        db.add(order)
        db.commit()
        order_id = order.id
    missing_address = client.post(
        f"/v1/orders/{order_id}/demo-payment-intent", headers=buyer_headers
    )
    assert missing_address.status_code == 409
    address = client.put(
        f"/v1/orders/{order_id}/shipping",
        headers=buyer_headers,
        json={
            "full_name": "Buyer Name",
            "phone_e164": "+919876543210",
            "address": "14 Market Road, Apt 3",
            "city": "Mumbai",
            "pincode": "400001",
        },
    )
    assert address.status_code == 200
    intent = client.post(f"/v1/orders/{order_id}/demo-payment-intent", headers=buyer_headers)
    assert intent.status_code == 200
    bad = client.post(
        "/v1/webhooks/payments", content=b"{}", headers={"X-Provider-Signature": "invalid"}
    )
    assert bad.status_code == 401

    def send_event(event_id, amount):
        body = json.dumps(
            {
                "event_id": event_id,
                "event_type": "payment.succeeded",
                "order_id": str(order_id),
                "amount_paise": amount,
            },
            separators=(",", ":"),
        ).encode()
        signature = hmac.new(
            settings.payment_webhook_secret.encode(), body, hashlib.sha256
        ).hexdigest()
        return client.post(
            "/v1/webhooks/payments",
            content=body,
            headers={"Content-Type": "application/json", "X-Provider-Signature": signature},
        )

    assert send_event("evt-one", 1).status_code == 409
    paid = send_event("evt-two", 2500000)
    assert paid.status_code == 200
    assert send_event("evt-two", 2500000).json()["duplicate"] is True
    blank_tracking = client.post(
        f"/v1/orders/{order_id}/mark-shipped?tracking_code=%20%20%20%20", headers=seller_headers
    )
    assert blank_tracking.status_code == 422
    shipped = client.post(
        f"/v1/orders/{order_id}/mark-shipped?tracking_code=IN123456789", headers=seller_headers
    )
    assert shipped.status_code == 200 and shipped.json()["status"] == "shipped"
    shipment = client.put(
        f"/v1/orders/{order_id}/shipment",
        headers=seller_headers,
        json={"carrier_name": "Blue Dart", "tracking_reference": "BD12345678"},
    )
    assert shipment.status_code == 200
    assert shipment.json()["shipment"]["carrier"] == "blue-dart"

    event_time = now_utc().isoformat()

    def send_carrier_event(event_id, status, occurred_at=event_time, signature_override=None):
        body = json.dumps(
            {
                "event_id": event_id,
                "order_id": str(order_id),
                "tracking_reference": "BD12345678",
                "status": status,
                "occurred_at": occurred_at,
            },
            separators=(",", ":"),
        ).encode()
        signature = hmac.new(
            settings.carrier_webhook_secret.encode(), body, hashlib.sha256
        ).hexdigest()
        return client.post(
            "/v1/webhooks/shipments/blue-dart",
            content=body,
            headers={"X-Carrier-Signature": signature_override or signature},
        )

    assert (
        send_carrier_event("carrier-forged", "in_transit", signature_override="invalid").status_code
        == 401
    )
    assert send_carrier_event("carrier-event-1", "in_transit").status_code == 200
    assert send_carrier_event("carrier-event-1", "in_transit").json()["duplicate"] is True
    assert send_carrier_event("carrier-event-1", "delayed").status_code == 409
    stale = send_carrier_event(
        "carrier-event-stale", "delayed", (now_utc() - timedelta(hours=1)).isoformat()
    )
    assert stale.status_code == 200 and stale.json()["stale"] is True
    assert stale.json()["status"] == "in_transit"
    assert (
        send_carrier_event(
            "carrier-event-2", "delayed", (now_utc() + timedelta(seconds=1)).isoformat()
        ).status_code
        == 200
    )
    blocked_confirmation = client.post(
        f"/v1/orders/{order_id}/confirm-delivery", headers=buyer_headers
    )
    assert blocked_confirmation.status_code == 409
    assert (
        send_carrier_event(
            "carrier-event-3", "in_transit", (now_utc() + timedelta(seconds=2)).isoformat()
        ).status_code
        == 200
    )
    history = client.get(f"/v1/orders/{order_id}/shipment-events", headers=buyer_headers)
    assert history.status_code == 200
    assert [item["sequence"] for item in history.json()["items"]] == [1, 2, 3, 4, 5, 6]
    assert (
        history.json()["items"][1]["previous_event_hash"]
        == history.json()["items"][0]["event_hash"]
    )
    delivered = client.post(f"/v1/orders/{order_id}/confirm-delivery", headers=buyer_headers)
    assert delivered.status_code == 200 and delivered.json()["status"] == "delivered"
    final_history = client.get(f"/v1/orders/{order_id}/shipment-events", headers=buyer_headers)
    assert final_history.json()["items"][-1]["status"] == "delivered"
    assert final_history.json()["items"][-1]["sequence"] == 7


def test_cashfree_checkout_is_idempotent_and_signed_success_pays_order(client, monkeypatch):
    import json

    from crowd.config import settings
    from crowd.database import SessionLocal
    from crowd.models import Auction, AuctionStatus, Order, OrderStatus, PaymentIntent, now_utc
    from crowd.payments import CashfreeProvider, cashfree_webhook_signature
    from sqlalchemy import select

    monkeypatch.setattr(settings, "cashfree_client_id", "sandbox-client")
    monkeypatch.setattr(
        settings, "cashfree_client_secret", "sandbox-secret-do-not-use-in-production"
    )
    monkeypatch.setattr(settings, "cashfree_environment", "sandbox")
    seller, seller_headers = register(client, "checkout-seller@example.com", "Seller")
    buyer, buyer_headers = register(client, "checkout-buyer@example.com", "Buyer")
    auction_id = create_auction(client, seller_headers)
    with SessionLocal() as db:
        auction = db.get(Auction, uuid.UUID(auction_id))
        auction.status = AuctionStatus.ENDED
        order = Order(
            id=uuid.uuid4(),
            auction_id=auction.id,
            buyer_id=uuid.UUID(buyer["id"]),
            seller_id=uuid.UUID(seller["id"]),
            total_paise=250050,
            status=OrderStatus.AWAITING_PAYMENT,
            payment_deadline=now_utc() + timedelta(hours=1),
        )
        db.add(order)
        db.commit()
        order_id = order.id
    shipping = client.put(
        f"/v1/orders/{order_id}/shipping",
        headers=buyer_headers,
        json={
            "full_name": "Buyer Name",
            "phone_e164": "+919876543210",
            "address": "14 Market Road, Apt 3",
            "city": "Mumbai",
            "pincode": "400001",
        },
    )
    assert shipping.status_code == 200

    calls = []

    def fake_create(self, **kwargs):
        calls.append(kwargs)
        return {
            "provider_order_id": CashfreeProvider.provider_order_id(kwargs["order_id"]),
            "payment_session_id": "session_sandbox_checkout_token",
        }

    monkeypatch.setattr(CashfreeProvider, "create_order", fake_create)
    monkeypatch.setattr(
        CashfreeProvider,
        "fetch_session",
        lambda self, provider_order_id, amount_paise: "session_sandbox_checkout_token",
    )
    first = client.post(f"/v1/orders/{order_id}/payment-intent", headers=buyer_headers)
    second = client.post(f"/v1/orders/{order_id}/payment-intent", headers=buyer_headers)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json() == second.json()
    assert first.json()["checkout"] == {"session_id": "session_sandbox_checkout_token"}
    assert first.headers["cache-control"] == "private, no-store"
    assert len(calls) == 1
    assert calls[0]["amount_paise"] == 250050
    assert calls[0]["customer_phone_e164"] == "+919876543210"

    provider_order_id = CashfreeProvider.provider_order_id(order_id)
    event = {
        "type": "PAYMENT_SUCCESS_WEBHOOK",
        "data": {
            "order": {
                "order_id": provider_order_id,
                "order_amount": 2500.50,
                "order_currency": "INR",
            },
            "payment": {
                "cf_payment_id": "123456789",
                "payment_status": "SUCCESS",
                "payment_amount": 2500.50,
                "payment_currency": "INR",
                "payment_time": now_utc().isoformat(),
            },
        },
    }
    body = json.dumps(event, separators=(",", ":")).encode()
    timestamp = "2026-12-11T12:00:00+05:30"
    headers = {
        "x-idempotency-key": "evt-checkout-success-01",
        "x-webhook-timestamp": timestamp,
        "x-webhook-signature": cashfree_webhook_signature(
            settings.cashfree_client_secret, timestamp, body
        ),
    }
    forged = client.post(
        "/v1/webhooks/payments/cashfree",
        content=body,
        headers={**headers, "x-webhook-signature": "invalid"},
    )
    assert forged.status_code == 401
    failed_event = json.loads(body)
    failed_event["type"] = "PAYMENT_FAILED_WEBHOOK"
    failed_event["data"]["payment"]["payment_status"] = "FAILED"
    failed_body = json.dumps(failed_event, separators=(",", ":")).encode()
    failed_headers = {
        "x-idempotency-key": "evt-checkout-failure-01",
        "x-webhook-timestamp": timestamp,
        "x-webhook-signature": cashfree_webhook_signature(
            settings.cashfree_client_secret, timestamp, failed_body
        ),
    }
    failed = client.post(
        "/v1/webhooks/payments/cashfree", content=failed_body, headers=failed_headers
    )
    assert failed.status_code == 200
    retried = client.post(f"/v1/orders/{order_id}/payment-intent", headers=buyer_headers)
    assert retried.status_code == 200 and retried.json() == first.json()
    paid = client.post("/v1/webhooks/payments/cashfree", content=body, headers=headers)
    duplicate = client.post("/v1/webhooks/payments/cashfree", content=body, headers=headers)
    assert paid.status_code == 200 and paid.json()["duplicate"] is False
    assert duplicate.status_code == 200 and duplicate.json()["duplicate"] is True
    altered_event = json.loads(body)
    altered_event["data"]["payment"]["payment_amount"] = 2500.51
    altered_body = json.dumps(altered_event, separators=(",", ":")).encode()
    altered_headers = {
        **headers,
        "x-webhook-signature": cashfree_webhook_signature(
            settings.cashfree_client_secret, timestamp, altered_body
        ),
    }
    altered = client.post(
        "/v1/webhooks/payments/cashfree", content=altered_body, headers=altered_headers
    )
    assert altered.status_code == 200 and altered.json()["payload_mismatch"] is True
    with SessionLocal() as db:
        assert db.get(Order, order_id).status == OrderStatus.PAID
        assert (
            db.scalar(select(PaymentIntent).where(PaymentIntent.order_id == order_id)).status
            == "paid"
        )


def test_discovery_opt_in_ranking_and_forget(client):
    seller, auth = register(client, "discovery-seller@example.com")
    buyer_profile, buyer = register(client, "discovery-buyer@example.com")
    assert client.post(
        "/v1/seller/verification/demo", headers=auth, json={"pan": "ABCDE1234F"}
    ).is_success
    now = now_utc()
    with SessionLocal.begin() as db:
        ids = []
        for i, category in enumerate(["art", "music", "music", "music"]):
            lot = Auction(
                seller_id=uuid.UUID(seller["id"]),
                title=f"Collectible {category} number {i}",
                description="Listing for discovery integration testing.",
                category=category,
                condition="good",
                image_urls=[],
                city="Pune",
                pincode="411001",
                starting_price_paise=100000,
                status=AuctionStatus.ACTIVE,
                start_at=now - timedelta(hours=1),
                end_at=now + timedelta(hours=i + 1),
                visibility="visible" if i < 3 else "hidden",
            )
            db.add(lot)
            db.flush()
            ids.append(str(lot.id))
    base = "/v1/discovery/"

    def picks():
        return client.get(base + "picks", headers=buyer).json()

    view = base + "views/" + ids[1]
    assert client.post(view, headers=buyer).status_code == 204
    assert picks() == {"enabled": False, "items": []}
    assert client.put(base + "preferences", headers=buyer, json={"enabled": True}).is_success
    assert picks()["items"][0]["id"] == ids[0]
    neighbor, neighbor_auth = register(client, "discovery-neighbor@example.com")
    assert client.put(base + "preferences", headers=neighbor_auth, json={"enabled": True}).is_success
    with SessionLocal.begin() as db:
        neighbor_id = uuid.UUID(neighbor["id"])
        db.add_all(
            [
                UserEvent(user_id=neighbor_id, auction_id=uuid.UUID(ids[1]), event_type="detail_view"),
                UserEvent(user_id=neighbor_id, auction_id=uuid.UUID(ids[2]), event_type="watch_add"),
            ]
        )
    assert client.get(base + "seller", headers=buyer).status_code == 403
    assert client.get(base + "seller", headers=auth).json()["bids"] == 0
    assert client.get(base + "review", headers=buyer).status_code == 403
    for _ in range(2):
        assert client.post(base + "opened/" + ids[0], headers=buyer).status_code == 204
    with SessionLocal.begin() as db:
        db.get(User, uuid.UUID(seller["id"])).is_moderator = True
    report = client.get(base + "review", headers=auth).json()
    assert report["experiment"][0]["accounts"] == report["experiment"][0]["opened"] == 1
    assert report["flags"] == []
    results = client.get(base + "search", params={"q": "music under ₹1,100"}).json()["items"]
    assert [x["id"] for x in results] == ids[1:3]
    assert not client.get(base + "search", params={"q": "music under 500"}).json()["items"]
    assert (
        client.post(
            base + "visual",
            headers=buyer,
            files={"file": ("fake.jpg", b"not an image", "image/jpeg")},
        ).status_code
        == 422
    )
    for _ in range(2):
        assert client.post(view, headers=buyer).status_code == 204
    assert [x["id"] for x in picks()["items"]] == [ids[2], ids[0]]
    assert client.get(base + "picks", headers=auth).json()["enabled"] is False
    assert client.get(base + "similar/" + ids[1]).json()["items"][0]["id"] == ids[2]
    assert client.get(base + "similar/" + ids[3]).status_code == 404
    payload = {"category": "music", "condition": "good", "starting_price_paise": 100000}
    assert client.post(base + "forecast", headers=buyer, json=payload).status_code == 403
    estimate = client.post(base + "forecast", headers=auth, json=payload).json()
    assert estimate["source"] == "Synthetic demo sales" and estimate["final_paise"] >= 100000
    assert estimate["lower_paise"] <= estimate["final_paise"] <= estimate["upper_paise"]
    assert estimate["absolute_error_p90_paise"] > 0
    assert 0 <= estimate["holdout_coverage"] <= 1
    with engine.connect() as conn:
        assert conn.scalar(
            text("SELECT count(*) FROM user_events WHERE user_id = :user_id"),
            {"user_id": buyer_profile["id"]},
        ) == 1
    assert client.put(base + "preferences", headers=buyer, json={"enabled": False}).is_success
    assert not picks()["enabled"]
    with engine.connect() as conn:
        assert conn.scalar(
            text("SELECT count(*) FROM user_events WHERE user_id = :user_id"),
            {"user_id": buyer_profile["id"]},
        ) == 0


def test_concepts_signals_and_visual_distance():
    from crowd.find import concepts, local_path, signature
    from crowd.insights import signals, velocity_limit
    from PIL import Image

    assert concepts("ghadi घड़ी watch") == {"watch"}
    assert concepts("bike") == concepts("bicycle")
    assert local_path("https://external.invalid/watch.jpg") is None
    assert local_path("/practice/../secrets.jpg") is None
    assert signature(Image.new("RGB", (20, 20), "red")) != signature(
        Image.new("RGB", (20, 20), "blue")
    )
    assert velocity_limit([2] * 19) is None
    assert velocity_limit([2] * 20 + [200]) == 6
    assert signals(3, 2, 2, 60) == []
    assert len(signals(16, 2, 12, 45)) == 3


def test_visual_rejects_weak_neighbors(tmp_path, monkeypatch):
    from crowd import find
    from PIL import Image

    for name in ("red", "blue"):
        Image.new("RGB", (32, 32), name).save(tmp_path / (name + ".jpg"))
    monkeypatch.setattr(find, "local_path", lambda name: tmp_path / name)
    raw = (tmp_path / "red.jpg").read_bytes()
    weak = {"image_urls": ["blue.jpg"]}
    strong = {"image_urls": ["red.jpg"]}
    assert find.visual(raw, "JPEG", [weak]) == []
    assert find.visual(raw, "JPEG", [weak, strong]) == [strong]




def test_coordinated_activity_requires_repeated_multi_lot_evidence():
    from crowd.insights import coordinated_activity

    assert not coordinated_activity(1, 20)
    assert not coordinated_activity(3, 5)
    assert coordinated_activity(3, 6)



def test_demo_forecast_artifacts_include_holdout_calibration():
    from crowd.demo_weights import MODELS

    for model in MODELS.values():
        assert model["test_count"] == 24
        assert model["p90_abs_error_paise"] > 0
        assert 0.9 <= model["holdout_coverage"] <= 1


def test_hybrid_discovery_uses_opted_in_cointerest_for_cold_start_fallback():
    from types import SimpleNamespace

    from crowd.discovery_api import rank

    candidates = [
        SimpleNamespace(
            id=uuid.uuid4(), title=f"Collectible item {index}", category="music",
            condition="good", starting_price_paise=100000, image_urls=[], city="Pune",
            current_bid_paise=None, end_at=now_utc(),
        )
        for index in range(8)
    ]
    held_out_positive = candidates[-1].id
    baseline_ids = [item["id"] for item in rank(candidates, [])]
    hybrid = rank(candidates, [], collaborative={held_out_positive: 3})
    hybrid_ids = [item["id"] for item in hybrid]
    baseline_hit_at_6 = held_out_positive in baseline_ids
    hybrid_hit_at_6 = held_out_positive in hybrid_ids

    assert hybrid_hit_at_6 and not baseline_hit_at_6
    assert hybrid[0]["id"] == held_out_positive
    assert hybrid[0]["reason"] == "Popular with similar shoppers"
