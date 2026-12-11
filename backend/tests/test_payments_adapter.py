import json
import uuid
from decimal import Decimal
from urllib.error import HTTPError, URLError

import pytest
from crowd.config import settings
from crowd.payments import CashfreeProvider, PaymentProviderError, PaymentProviderOrderNotActive


class FakeResponse:
    status = 200

    def __init__(self, body):
        self.body = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, size=-1):
        return self.body[:size]


@pytest.fixture
def cashfree_settings(monkeypatch):
    monkeypatch.setattr(settings, "cashfree_client_id", "sandbox-client")
    monkeypatch.setattr(settings, "cashfree_client_secret", "sandbox-secret")
    monkeypatch.setattr(settings, "cashfree_environment", "sandbox")


def provider_response(order_id, amount=2500.5, currency="INR"):
    return {
        "order_id": order_id,
        "order_amount": amount,
        "order_currency": currency,
        "order_status": "ACTIVE",
        "payment_session_id": "session_sandbox_opaque_token",
    }


def test_production_collection_is_rejected_until_marketplace_seller_settlement_exists(
    monkeypatch, cashfree_settings
):
    monkeypatch.setattr(settings, "cashfree_environment", "production")
    assert not settings.cashfree_ready
    with pytest.raises(PaymentProviderError, match="not configured"):
        CashfreeProvider().create_order(
            order_id=uuid.uuid4(),
            amount_paise=250050,
            customer_phone_e164="+919876543210",
            expires_at="2026-12-11T18:00:00+00:00",
        )


def test_create_order_uses_exact_server_amount_and_stable_idempotency(
    monkeypatch, cashfree_settings
):
    order_id = uuid.uuid4()
    requests = []

    def fake_urlopen(request, timeout):
        requests.append(request)
        return FakeResponse(provider_response(CashfreeProvider.provider_order_id(order_id)))

    monkeypatch.setattr("crowd.payments.urlopen", fake_urlopen)
    provider = CashfreeProvider()
    one = provider.create_order(
        order_id=order_id,
        amount_paise=250050,
        customer_phone_e164="+919876543210",
        expires_at="2026-12-11T18:00:00+00:00",
    )
    two = provider.create_order(
        order_id=order_id,
        amount_paise=250050,
        customer_phone_e164="+919876543210",
        expires_at="2026-12-11T18:00:00+00:00",
    )

    assert one == two
    assert json.loads(requests[0].data)["order_amount"] == Decimal("2500.50")
    assert requests[0].get_header("X-idempotency-key") == requests[1].get_header(
        "X-idempotency-key"
    )
    assert json.loads(requests[0].data)["customer_details"]["customer_phone"] == "9876543210"
    assert "shipping_address" not in json.loads(requests[0].data)
    assert one["payment_session_id"] == "session_sandbox_opaque_token"


def test_duplicate_remote_order_is_recovered_and_validated(monkeypatch, cashfree_settings):
    order_id = uuid.uuid4()
    requests = []

    def fake_urlopen(request, timeout):
        requests.append(request)
        if request.method == "POST":
            raise HTTPError(request.full_url, 409, "already exists", {}, None)
        return FakeResponse(provider_response(CashfreeProvider.provider_order_id(order_id)))

    monkeypatch.setattr("crowd.payments.urlopen", fake_urlopen)
    result = CashfreeProvider().create_order(
        order_id=order_id,
        amount_paise=250050,
        customer_phone_e164="+919876543210",
        expires_at="2026-12-11T18:00:00+00:00",
    )
    assert len(requests) == 2
    assert requests[1].method == "GET"
    assert result["provider_order_id"] == CashfreeProvider.provider_order_id(order_id)


def test_retry_fetches_session_but_refuses_provider_order_that_is_already_paid(
    monkeypatch, cashfree_settings
):
    order_id = uuid.uuid4()
    monkeypatch.setattr(
        "crowd.payments.urlopen",
        lambda request, timeout: FakeResponse(
            {
                **provider_response(CashfreeProvider.provider_order_id(order_id)),
                "order_status": "PAID",
            }
        ),
    )
    with pytest.raises(PaymentProviderOrderNotActive):
        CashfreeProvider().fetch_session(CashfreeProvider.provider_order_id(order_id), 250050)


@pytest.mark.parametrize(("amount", "currency"), [(2500.49, "INR"), (2500.50, "USD")])
def test_provider_response_must_match_order_total_and_currency(
    monkeypatch, cashfree_settings, amount, currency
):
    order_id = uuid.uuid4()
    monkeypatch.setattr(
        "crowd.payments.urlopen",
        lambda request, timeout: FakeResponse(
            provider_response(CashfreeProvider.provider_order_id(order_id), amount, currency)
        ),
    )
    with pytest.raises(PaymentProviderError):
        CashfreeProvider().create_order(
            order_id=order_id,
            amount_paise=250050,
            customer_phone_e164="+919876543210",
            expires_at="2026-12-11T18:00:00+00:00",
        )


def test_timeout_is_reported_without_leaking_provider_response(monkeypatch, cashfree_settings):
    monkeypatch.setattr(
        "crowd.payments.urlopen",
        lambda request, timeout: (_ for _ in ()).throw(URLError("timeout")),
    )
    with pytest.raises(PaymentProviderError, match="temporarily unavailable"):
        CashfreeProvider().create_order(
            order_id=uuid.uuid4(),
            amount_paise=250050,
            customer_phone_e164="+919876543210",
            expires_at="2026-12-11T18:00:00+00:00",
        )


def test_refund_uses_exact_amount_stable_idempotency_and_validates_response(
    monkeypatch, cashfree_settings
):
    requests = []

    def fake_urlopen(request, timeout):
        requests.append(request)
        return FakeResponse(
            {
                "refund_id": "cr0123456789abcdef0123456789abcdef",
                "refund_amount": 1250.25,
                "refund_currency": "INR",
                "refund_status": "PENDING",
                "cf_refund_id": "provider-ref-1",
            }
        )

    monkeypatch.setattr("crowd.payments.urlopen", fake_urlopen)
    provider = CashfreeProvider()
    kwargs = {
        "provider_order_id": "crowd_0123456789abcdef0123456789abcdef_1",
        "provider_refund_id": "cr0123456789abcdef0123456789abcdef",
        "amount_paise": 125025,
    }
    result = provider.create_refund(**kwargs)
    provider.create_refund(**kwargs)
    assert result == {"provider_refund_reference": "provider-ref-1", "status": "pending"}
    assert json.loads(requests[0].data)["refund_amount"] == Decimal("1250.25")
    assert requests[0].get_header("X-idempotency-key") == requests[1].get_header(
        "X-idempotency-key"
    )
    assert requests[0].full_url.endswith("/orders/crowd_0123456789abcdef0123456789abcdef_1/refunds")


def test_refund_response_must_match_amount_and_currency(monkeypatch, cashfree_settings):
    monkeypatch.setattr(
        "crowd.payments.urlopen",
        lambda request, timeout: FakeResponse(
            {
                "refund_id": "refund123",
                "refund_amount": 1.00,
                "refund_currency": "USD",
                "refund_status": "SUCCESS",
            }
        ),
    )
    with pytest.raises(PaymentProviderError, match="did not match"):
        CashfreeProvider().create_refund(
            provider_order_id="crowd_0123456789abcdef0123456789abcdef_1",
            provider_refund_id="refund123",
            amount_paise=100,
        )
