from datetime import timedelta

import pytest
from crowd.config import settings
from crowd.database import SessionLocal, engine
from crowd.main import app
from crowd.ml import assess_listing_risk, suggest_listing_category, suggest_listing_price
from crowd.models import Auction, AuctionStatus, Order, OrderStatus, User, now_utc
from crowd.security import hash_password
from fastapi.testclient import TestClient
from sqlalchemy import text


@pytest.fixture(scope="module")
def client():
    enabled_before = settings.settlement_worker_enabled
    settings.settlement_worker_enabled = False
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        settings.settlement_worker_enabled = enabled_before


@pytest.fixture(autouse=True)
def clean_database():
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


def test_category_suggestion():
    result = suggest_listing_category(title="Vintage acoustic guitar", description="Wooden guitar with case", category_hint="home")
    assert result["suggested_category"] == "music"
    assert result["confidence"] > 0


def test_listing_triage_flags_contact_and_link():
    result = assess_listing_risk(
        title="CHEAP PHONE DEAL",
        description="Call me on +919999999999 or visit https://example.com for bank transfer outside crowd",
        category="electronics",
        image_count=1,
    )
    codes = {flag["code"] for flag in result["flags"]}
    assert "contact_info" in codes
    assert "external_link" in codes
    assert "spam_keyword" in codes
    assert result["risk_level"] in {"medium", "high"}


def test_price_suggestion_uses_sold_comparables():
    now = now_utc()
    with SessionLocal.begin() as db:
        seller = User(email="mlseller@example.com", password_hash=hash_password("crowd-test-password-123"), display_name="Seller", phone_e164="+916111111111", is_seller_verified=True, email_verified_at=now, phone_verified_at=now)
        buyer = User(email="mlbuyer@example.com", password_hash=hash_password("crowd-test-password-123"), display_name="Buyer", phone_e164="+916222222222", email_verified_at=now, phone_verified_at=now)
        db.add_all([seller, buyer])
        db.flush()
        for amount in (10000, 12000, 11000, 13000):
            auction = Auction(
                seller_id=seller.id,
                title="Test camera lot",
                description="Comparable sold camera listing for ML price suggestion tests.",
                category="electronics",
                condition="good",
                image_urls=["https://example.com/camera.jpg"],
                city="Mumbai",
                pincode="400001",
                starting_price_paise=8000,
                shipping_paise=0,
                reserve_price_paise=None,
                status=AuctionStatus.ENDED,
                start_at=now - timedelta(days=2),
                end_at=now - timedelta(days=1),
            )
            db.add(auction)
            db.flush()
            db.add(Order(
                auction_id=auction.id,
                buyer_id=buyer.id,
                seller_id=seller.id,
                item_price_paise=amount,
                shipping_paise=0,
                platform_fee_paise=0,
                tax_paise=0,
                total_paise=amount,
                status=OrderStatus.DELIVERED,
                payment_deadline=now - timedelta(hours=1),
            ))
    with SessionLocal() as db:
        suggestion = suggest_listing_price(
            db,
            category="electronics",
            condition="good",
            city="Mumbai",
            starting_price_paise=9000,
        )
    assert suggestion.comparable_count >= 4
    assert suggestion.expected_final_low_paise <= suggestion.expected_final_high_paise
    assert suggestion.suggested_start_paise > 0


def test_ml_endpoints_require_verified_seller():
    with TestClient(app) as client:
        reg = client.post('/v1/auth/register', json={
            'email': 'mluser@example.com',
            'phone_e164': '+916333333333',
            'password': 'crowd-test-password-123',
            'display_name': 'ML User'
        })
        assert reg.status_code == 202
        codes = reg.json()['dev_codes']
        for channel in ('email','phone'):
            ok = client.post('/v1/auth/verification/confirm', json={
                'verification_session': reg.json()['verification_session'],
                'channel': channel,
                'code': codes[channel],
            })
            assert ok.status_code == 200
        token = client.post('/v1/auth/token', json={'email':'mluser@example.com','password':'crowd-test-password-123'}).json()['access_token']
        headers = {'Authorization': f'Bearer {token}'}
        res = client.post('/v1/ml/listing-triage', headers=headers, json={
            'title': 'Vintage camera for sale',
            'description': 'Good condition camera with lens and charger included.',
            'category': 'electronics',
            'image_count': 2,
        })
        assert res.status_code == 403
