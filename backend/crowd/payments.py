"""Cashfree hosted-checkout adapter. No payment credentials or instruments enter CROWD."""

import base64
import hashlib
import hmac
import json
import uuid
from decimal import Decimal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from crowd.config import settings


class PaymentProviderError(Exception):
    """A provider call failed or returned an invalid response."""


class PaymentProviderOrderNotActive(PaymentProviderError):
    """Cashfree says the order is already paid, expired, or terminated."""


def cashfree_webhook_signature(secret: str, timestamp: str, raw_body: bytes) -> str:
    digest = hmac.new(secret.encode(), timestamp.encode() + raw_body, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


class CashfreeProvider:
    timeout_seconds = 8

    @staticmethod
    def provider_order_id(order_id: uuid.UUID, attempt_number: int = 1) -> str:
        # Cashfree accepts [A-Za-z0-9_-], up to 45 characters.
        return f"crowd_{order_id.hex}_{attempt_number}"

    @staticmethod
    def idempotency_key(order_id: uuid.UUID, attempt_number: int = 1) -> str:
        return str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"crowd:cashfree:order:{order_id}:{attempt_number}")
        )

    def create_order(
        self,
        *,
        order_id: uuid.UUID,
        amount_paise: int,
        customer_phone_e164: str,
        expires_at: str,
        attempt_number: int = 1,
    ) -> dict:
        if not settings.cashfree_ready:
            raise PaymentProviderError("Payment provider is not configured")
        if amount_paise < 100:
            raise PaymentProviderError("Cashfree checkout requires a minimum order of INR 1")
        provider_order_id = self.provider_order_id(order_id, attempt_number)
        phone = customer_phone_e164.removeprefix("+91")
        if len(phone) != 10 or not phone.isascii() or not phone.isdigit():
            raise PaymentProviderError("Cashfree requires a valid Indian mobile number")

        data = {
            "order_id": provider_order_id,
            "order_currency": "INR",
            "customer_details": {"customer_id": f"crowd_{order_id.hex}", "customer_phone": phone},
            "order_meta": {"payment_methods": "cc,dc,upi,nb"},
            "order_expiry_time": expires_at,
            "order_note": f"CROWD auction order {order_id}",
        }
        if settings.payment_return_url:
            data["order_meta"]["return_url"] = settings.payment_return_url
        if settings.payment_notify_url:
            data["order_meta"]["notify_url"] = settings.payment_notify_url

        # Encode paise as a decimal JSON number without converting through binary float.
        amount = Decimal(amount_paise) / Decimal(100)
        data["order_amount"] = "__CROWD_EXACT_AMOUNT__"
        payload = (
            json.dumps(data, separators=(",", ":"))
            .replace('"order_amount":"__CROWD_EXACT_AMOUNT__"', f'"order_amount":{amount:.2f}')
            .encode()
        )
        request = Request(
            f"{settings.cashfree_api_base_url}/orders",
            data=payload,
            headers=self._headers(self.idempotency_key(order_id, attempt_number)),
            method="POST",
        )
        try:
            response = self._send(request)
        except HTTPError as error:
            # A timed-out/replayed create may already exist remotely. Recover it rather than
            # generating another order or returning a duplicate-payment failure to the buyer.
            if error.code != 409:
                raise PaymentProviderError("Cashfree could not create the checkout") from None
            response = self.fetch_order(provider_order_id)
        except (URLError, TimeoutError, OSError, ValueError):
            raise PaymentProviderError("Cashfree checkout is temporarily unavailable") from None
        validated = self._validate_response(response, provider_order_id, amount_paise)
        if validated["order_status"] != "ACTIVE":
            raise PaymentProviderOrderNotActive("Cashfree order is no longer active")
        return validated

    def create_refund(
        self,
        *,
        provider_order_id: str,
        provider_refund_id: str,
        amount_paise: int,
    ) -> dict:
        if not settings.cashfree_ready:
            raise PaymentProviderError("Payment provider is not configured")
        if amount_paise < 100:
            raise PaymentProviderError("Cashfree refunds require a minimum amount of INR 1")
        if (
            not provider_refund_id.isascii()
            or not provider_refund_id.isalnum()
            or not 3 <= len(provider_refund_id) <= 40
        ):
            raise PaymentProviderError("Invalid Cashfree refund identifier")
        amount = Decimal(amount_paise) / Decimal(100)
        data = {
            "refund_id": provider_refund_id,
            "refund_note": "CROWD order refund",
            "refund_speed": "STANDARD",
            "refund_amount": "__CROWD_EXACT_AMOUNT__",
        }
        payload = (
            json.dumps(data, separators=(",", ":"))
            .replace('"refund_amount":"__CROWD_EXACT_AMOUNT__"', f'"refund_amount":{amount:.2f}')
            .encode()
        )
        idempotency_key = str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"crowd:cashfree:refund:{provider_refund_id}")
        )
        request = Request(
            f"{settings.cashfree_api_base_url}/orders/{provider_order_id}/refunds",
            data=payload,
            headers=self._headers(idempotency_key),
            method="POST",
        )
        try:
            response = self._send(request)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError):
            raise PaymentProviderError(
                "Cashfree refund is awaiting provider confirmation"
            ) from None
        try:
            returned_amount = Decimal(str(response["refund_amount"])) * 100
            returned_refund_id = response["refund_id"]
            currency = response["refund_currency"]
            status = response["refund_status"]
        except (KeyError, ArithmeticError, ValueError):
            raise PaymentProviderError("Cashfree returned an incomplete refund") from None
        if (
            not returned_amount.is_finite()
            or returned_amount != amount_paise
            or returned_refund_id != provider_refund_id
            or currency != "INR"
            or status
            not in {"PENDING", "PENDING_APPROVAL", "ONHOLD", "SUCCESS", "CANCELLED", "REJECTED"}
        ):
            raise PaymentProviderError("Cashfree refund did not match the CROWD request")
        return {
            "provider_refund_reference": str(response.get("cf_refund_id", "")) or None,
            "status": {
                "PENDING": "pending",
                "PENDING_APPROVAL": "pending_approval",
                "ONHOLD": "on_hold",
                "SUCCESS": "succeeded",
                "CANCELLED": "cancelled",
                "REJECTED": "rejected",
            }[status],
        }

    def fetch_order(self, provider_order_id: str) -> dict:
        request = Request(
            f"{settings.cashfree_api_base_url}/orders/{provider_order_id}",
            headers=self._headers(),
            method="GET",
        )
        try:
            return self._send(request)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError):
            raise PaymentProviderError("Cashfree checkout is temporarily unavailable") from None

    def fetch_session(self, provider_order_id: str, amount_paise: int) -> str:
        response = self.fetch_order(provider_order_id)
        validated = self._validate_response(response, provider_order_id, amount_paise)
        if response.get("order_status") != "ACTIVE":
            raise PaymentProviderOrderNotActive("Cashfree order is no longer active")
        return validated["payment_session_id"]

    @staticmethod
    def _headers(idempotency_key: str | None = None) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "x-api-version": settings.cashfree_api_version,
            "x-client-id": settings.cashfree_client_id or "",
            "x-client-secret": settings.cashfree_client_secret or "",
        }
        if idempotency_key:
            headers["x-idempotency-key"] = idempotency_key
        return headers

    def _send(self, request: Request) -> dict:
        with urlopen(request, timeout=self.timeout_seconds) as response:
            if response.status < 200 or response.status >= 300:
                raise PaymentProviderError("Cashfree returned an unsuccessful response")
            content = response.read(64 * 1024 + 1)
            if len(content) > 64 * 1024:
                raise PaymentProviderError("Cashfree response exceeded the allowed size")
        decoded = json.loads(content)
        if isinstance(decoded, list) and len(decoded) == 1 and isinstance(decoded[0], dict):
            decoded = decoded[0]
        if not isinstance(decoded, dict):
            raise PaymentProviderError("Cashfree returned an invalid response")
        return decoded

    @staticmethod
    def _validate_response(response: dict, provider_order_id: str, amount_paise: int) -> dict:
        try:
            returned_amount = Decimal(str(response["order_amount"])) * 100
            session = response["payment_session_id"]
            returned_order_id = response["order_id"]
            currency = response["order_currency"]
            order_status = response["order_status"]
        except (KeyError, ArithmeticError, ValueError):
            raise PaymentProviderError("Cashfree returned an incomplete order") from None
        if (
            not returned_amount.is_finite()
            or returned_amount != amount_paise
            or returned_order_id != provider_order_id
            or currency != "INR"
            or not isinstance(order_status, str)
            or order_status
            not in {"ACTIVE", "PAID", "EXPIRED", "TERMINATED", "TERMINATION_REQUESTED"}
            or not isinstance(session, str)
            or not session.startswith("session_")
            or len(session) > 2048
        ):
            raise PaymentProviderError("Cashfree order did not match the CROWD order")
        return {
            "provider_order_id": returned_order_id,
            "payment_session_id": session,
            "order_status": order_status,
        }
