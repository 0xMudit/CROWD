from crowd.config import settings
from crowd.verification import VerificationProviderError, deliver_code


def test_aws_email_delivery_uses_verified_sender_and_never_returns_code(monkeypatch):
    sent = {}

    class SesClient:
        def send_email(self, **kwargs):
            sent.update(kwargs)

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "verification_provider", "aws")
    monkeypatch.setattr(settings, "aws_ses_from_address", "no-reply@example.com")
    monkeypatch.setattr("crowd.verification._aws_client", lambda name: SesClient())

    assert deliver_code("email", "buyer@example.com", "123456") is None
    assert sent["FromEmailAddress"] == "no-reply@example.com"
    assert sent["Destination"] == {"ToAddresses": ["buyer@example.com"]}
    assert "123456" in sent["Content"]["Simple"]["Body"]["Text"]["Data"]


def test_aws_india_sms_delivery_uses_dlt_registration_and_transactional_route(monkeypatch):
    sent = {}

    class SmsClient:
        def send_text_message(self, **kwargs):
            sent.update(kwargs)

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "verification_provider", "aws")
    monkeypatch.setattr(settings, "aws_sms_origination_identity", "arn:aws:sms-voice:sender")
    monkeypatch.setattr(settings, "aws_india_entity_id", "entity-123")
    monkeypatch.setattr(settings, "aws_india_template_id", "template-456")
    monkeypatch.setattr("crowd.verification._aws_client", lambda name: SmsClient())

    assert deliver_code("phone", "+919876543210", "123456") is None
    assert sent["MessageType"] == "TRANSACTIONAL"
    assert sent["TimeToLive"] == 600
    assert sent["DestinationCountryParameters"] == {
        "IN_ENTITY_ID": "entity-123",
        "IN_TEMPLATE_ID": "template-456",
    }


def test_production_never_falls_back_to_returning_development_codes(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "verification_provider", "development")
    monkeypatch.setattr(settings, "allow_dev_verification_codes", True)

    try:
        deliver_code("email", "buyer@example.com", "123456")
    except VerificationProviderError:
        pass
    else:
        raise AssertionError("production must not return a development verification code")
