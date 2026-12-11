"""Provider boundary for hosted seller identity verification."""

import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from crowd.config import settings


class KycProviderError(Exception):
    """Provider is unavailable or returned an unusable response."""


@dataclass(frozen=True)
class KycSession:
    session_id: str
    status: str
    url: str
    expires_at: str | None


class KycProvider(Protocol):
    def create_session(self, user_id: str, email: str, phone: str, retry: int) -> KycSession: ...

    def resume_session(self, session_id: str) -> str: ...

    def get_session(self, session_id: str) -> dict: ...


class OkycProvider:
    def _request(self, method: str, path: str, payload: dict | None = None, key: str | None = None):
        if not settings.seller_kyc_ready:
            raise KycProviderError("KYC provider is not configured")
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {
            "Authorization": f"Bearer {settings.okyc_secret_key}",
            "Accept": "application/json",
        }
        if body is not None:
            headers["Content-Type"] = "application/json"
        if key:
            headers["Idempotency-Key"] = key
        request = Request(
            f"{settings.okyc_api_base_url.rstrip('/')}{path}",
            data=body,
            headers=headers,
            method=method,
        )
        try:
            with urlopen(request, timeout=8) as response:
                return json.loads(response.read())
        except (
            HTTPError,
            URLError,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
            UnicodeDecodeError,
        ) as exc:
            raise KycProviderError("KYC provider request failed") from exc

    def create_session(self, user_id: str, email: str, phone: str, retry: int) -> KycSession:
        payload = {
            "workflow_id": settings.okyc_workflow_id,
            "reference_id": user_id,
            "country": "IN",
            "locale": "en",
            "prefill": {"email": email, "phone": phone},
        }
        if settings.okyc_redirect_url:
            payload["redirect_url"] = settings.okyc_redirect_url
        result = self._request(
            "POST",
            "/v1/sessions",
            payload,
            key=f"crowd-kyc-{user_id}-{retry}",
        )
        if not isinstance(result, dict):
            raise KycProviderError("KYC provider returned an invalid response")
        session_id, url = result.get("id"), result.get("url")
        if not isinstance(session_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id):
            raise KycProviderError("KYC provider returned an invalid session")
        if not isinstance(url, str) or not url.startswith("https://verify.okyc.stream/"):
            raise KycProviderError("KYC provider returned an invalid session URL")
        return KycSession(
            session_id, str(result.get("status", "created")), url, result.get("expires_at")
        )

    def get_session(self, session_id: str) -> dict:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id):
            raise KycProviderError("KYC provider session is invalid")
        result = self._request("GET", f"/v1/sessions/{session_id}")
        if not isinstance(result, dict):
            raise KycProviderError("KYC provider returned an invalid response")
        return result

    def resume_session(self, session_id: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id):
            raise KycProviderError("KYC provider session is invalid")
        result = self._request("POST", f"/v1/sessions/{session_id}/client_token")
        if not isinstance(result, dict):
            raise KycProviderError("KYC provider returned an invalid response")
        token = result.get("client_token")
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", token):
            raise KycProviderError("KYC provider returned an invalid client token")
        return f"https://verify.okyc.stream/s/{session_id}#t={token}"


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    if not signature_header or not settings.okyc_webhook_secret:
        return False
    parts = dict(part.split("=", 1) for part in signature_header.split(",") if "=" in part)
    timestamp, signature = parts.get("t"), parts.get("v1")
    if not timestamp or not signature or not timestamp.isdigit():
        return False
    if abs(time.time() - int(timestamp)) > 300:
        return False
    signed = timestamp.encode() + b"." + raw_body
    expected = hmac.new(settings.okyc_webhook_secret.encode(), signed, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def normalized_provider_status(session: dict) -> tuple[str, str | None]:
    status = str(session.get("status", "")).lower()
    reason = (
        session.get("decision", {}).get("reason_code")
        if isinstance(session.get("decision"), dict)
        else None
    )
    safe_reason = re.sub(r"[^a-zA-Z0-9_.-]", "", str(reason))[:64] if reason else None
    mapping = {
        "created": "pending",
        "started": "pending",
        "processing": "pending",
        "approved": "verified",
        "declined": "rejected",
        "expired": "expired",
        "cancelled": "expired",
        "review": "manual_review",
        "resubmission_requested": "manual_review",
    }
    if status not in mapping:
        raise KycProviderError("KYC provider returned an unsupported status")
    return mapping[status], safe_reason
