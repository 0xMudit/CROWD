"""Apply signed Cashfree payment, refund, and dispute events idempotently."""

from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from crowd.models import (
    Order,
    OrderStatus,
    OutboxEvent,
    PaymentDispute,
    PaymentEvent,
    PaymentEventAnomaly,
    PaymentIntent,
    PaymentRefund,
)


def paise_from_rupees(value) -> int:
    amount = Decimal(str(value)) * 100
    if not amount.is_finite() or amount != amount.to_integral_value():
        raise ValueError("invalid money amount")
    return int(amount)


def parse_provider_time(value: str) -> datetime:
    if not isinstance(value, str):
        raise TypeError("missing provider payment time")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("provider payment time must include a timezone")
    return parsed.astimezone(UTC)


def _add_anomaly(
    db: Session,
    *,
    event_id: str,
    order_id,
    reason_code: str,
    original_hash: str | None,
    received_hash: str,
    expected_amount: int | None = None,
    observed_amount: int | None = None,
    observed_currency: str | None = None,
) -> None:
    if db.scalar(
        select(PaymentEventAnomaly.id).where(
            PaymentEventAnomaly.provider_event_id == event_id,
            PaymentEventAnomaly.received_payload_hash == received_hash,
        )
    ):
        return
    db.add(
        PaymentEventAnomaly(
            provider_event_id=event_id,
            order_id=order_id,
            reason_code=reason_code,
            original_payload_hash=original_hash,
            received_payload_hash=received_hash,
            expected_amount_paise=expected_amount,
            observed_amount_paise=observed_amount,
            observed_currency=observed_currency,
            status="open",
        )
    )


def _existing_event(db: Session, event_id: str, payload_hash: str):
    existing = db.get(PaymentEvent, event_id)
    if not existing:
        return None
    if existing.payload_hash == payload_hash:
        return {"received": True, "duplicate": True}
    _add_anomaly(
        db,
        event_id=event_id,
        order_id=existing.order_id,
        reason_code="duplicate_event_payload_mismatch",
        original_hash=existing.payload_hash,
        received_hash=payload_hash,
    )
    db.commit()
    return {"received": True, "duplicate": True, "payload_mismatch": True}


def _event_order_reference(event_type: str, data: dict) -> str | None:
    if event_type.startswith("PAYMENT_"):
        return data.get("order", {}).get("order_id")
    if event_type in {"REFUND_STATUS_WEBHOOK", "AUTO_REFUND_STATUS_WEBHOOK"}:
        return data.get("refund", data.get("auto_refund", {})).get("order_id")
    if event_type.startswith("DISPUTE_"):
        return data.get("order_details", {}).get("order_id")
    return None


def process_cashfree_event(
    db: Session,
    *,
    payload: dict,
    event_id: str,
    payload_hash: str,
) -> dict:
    duplicate_result = _existing_event(db, event_id, payload_hash)
    if duplicate_result:
        return duplicate_result
    try:
        event_type = payload["type"]
        data = payload["data"]
        if not isinstance(event_type, str) or not isinstance(data, dict):
            raise TypeError
        provider_order_id = _event_order_reference(event_type, data)
        if not isinstance(provider_order_id, str) or not 1 <= len(provider_order_id) <= 80:
            return {"received": True, "ignored": True}
    except (KeyError, TypeError, ValueError):
        return {"received": True, "ignored": True}

    intent_ref = db.scalar(
        select(PaymentIntent).where(PaymentIntent.provider_order_id == provider_order_id)
    )
    if not intent_ref:
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=None,
            reason_code="provider_order_unmatched",
            original_hash=None,
            received_hash=payload_hash,
        )
        db.commit()
        return {"received": True, "ignored": True}
    order = db.scalar(select(Order).where(Order.id == intent_ref.order_id).with_for_update())
    if not order:
        return {"received": True, "ignored": True}
    intent = db.scalar(
        select(PaymentIntent).where(PaymentIntent.id == intent_ref.id).with_for_update()
    )
    if not intent:
        return {"received": True, "ignored": True}
    # A retry can pass the first duplicate check while it waits on the order lock.
    duplicate_result = _existing_event(db, event_id, payload_hash)
    if duplicate_result:
        return duplicate_result

    payment_id = refund_id = None
    if event_type.startswith("PAYMENT_"):
        payment_id = str(data.get("payment", {}).get("cf_payment_id", "")) or None
    elif event_type in {"REFUND_STATUS_WEBHOOK", "AUTO_REFUND_STATUS_WEBHOOK"}:
        refund_id = (
            str(data.get("refund", data.get("auto_refund", {})).get("refund_id", "")) or None
        )
    db.add(
        PaymentEvent(
            provider_event_id=event_id,
            order_id=order.id,
            payment_intent_id=intent.id,
            provider_payment_id=payment_id,
            provider_refund_id=refund_id,
            event_type=event_type[:40],
            payload_hash=payload_hash,
        )
    )

    if event_type in {
        "PAYMENT_SUCCESS_WEBHOOK",
        "PAYMENT_FAILED_WEBHOOK",
        "PAYMENT_USER_DROPPED_WEBHOOK",
    }:
        _process_payment(db, order, intent, event_type, data, event_id, payload_hash)
    elif event_type == "REFUND_STATUS_WEBHOOK":
        _process_refund(db, order, intent, data, event_id, payload_hash)
    elif event_type.startswith("DISPUTE_"):
        _process_dispute(db, order, intent, event_type, data, event_id, payload_hash)
    elif event_type == "AUTO_REFUND_STATUS_WEBHOOK":
        # Automatic provider refunds may predate an order or CROWD refund record; keep the
        # signed event, then reconcile it through the operator view instead of guessing.
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="automatic_refund_requires_review",
            original_hash=None,
            received_hash=payload_hash,
        )
    else:
        return {"received": True, "ignored": True}

    db.commit()
    return {"received": True, "duplicate": False}


def _process_payment(db, order, intent, event_type, data, event_id, payload_hash):
    payment = data.get("payment")
    provider_order = data.get("order")
    if not isinstance(payment, dict) or not isinstance(provider_order, dict):
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="malformed_payment_event",
            original_hash=None,
            received_hash=payload_hash,
        )
        intent.status = "manual_review"
        return
    status_map = {
        "PAYMENT_SUCCESS_WEBHOOK": "SUCCESS",
        "PAYMENT_FAILED_WEBHOOK": "FAILED",
        "PAYMENT_USER_DROPPED_WEBHOOK": "USER_DROPPED",
    }
    if payment.get("payment_status") != status_map[event_type]:
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="payment_event_status_mismatch",
            original_hash=None,
            received_hash=payload_hash,
        )
        intent.status = "manual_review"
        return
    if event_type != "PAYMENT_SUCCESS_WEBHOOK":
        if intent.status not in {"paid", "late_success", "manual_review"}:
            intent.status = "failed" if event_type == "PAYMENT_FAILED_WEBHOOK" else "user_dropped"
        return

    try:
        received_amount = paise_from_rupees(payment["payment_amount"])
        provider_order_amount = paise_from_rupees(provider_order["order_amount"])
        paid_at = parse_provider_time(payment["payment_time"])
        currency = payment["payment_currency"]
        order_currency = provider_order["order_currency"]
    except (KeyError, InvalidOperation, TypeError, ValueError):
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="invalid_payment_evidence",
            original_hash=None,
            received_hash=payload_hash,
            expected_amount=intent.amount_paise,
        )
        intent.status = "manual_review"
        return
    if (
        received_amount != intent.amount_paise
        or provider_order_amount != order.total_paise
        or intent.amount_paise != order.total_paise
        or currency != "INR"
        or order_currency != "INR"
        or intent.currency != "INR"
    ):
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="payment_amount_or_currency_mismatch",
            original_hash=None,
            received_hash=payload_hash,
            expected_amount=intent.amount_paise,
            observed_amount=received_amount,
            observed_currency=str(currency)[:3] if currency is not None else None,
        )
        intent.status = "manual_review"
        return

    existing_capture = db.scalar(
        select(PaymentEvent.provider_payment_id).where(
            PaymentEvent.payment_intent_id == intent.id,
            PaymentEvent.event_type == "PAYMENT_SUCCESS_WEBHOOK",
            PaymentEvent.provider_payment_id.is_not(None),
            PaymentEvent.provider_event_id != event_id,
        )
    )
    current_payment_id = str(payment.get("cf_payment_id", ""))
    if existing_capture:
        if existing_capture == current_payment_id:
            return
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="multiple_successful_payment_ids",
            original_hash=None,
            received_hash=payload_hash,
            expected_amount=intent.amount_paise,
            observed_amount=received_amount,
            observed_currency=currency,
        )
        intent.status = "manual_review"
        return

    order_snapshot_matches = (
        order.buyer_id == intent.buyer_id
        and order.payment_deadline == intent.checkout_deadline
        and order.status == OrderStatus.AWAITING_PAYMENT
    )
    if not order_snapshot_matches or paid_at > intent.checkout_deadline:
        intent.status = "late_success"
        return
    if not all(
        (
            order.shipping_name,
            order.shipping_phone_e164,
            order.shipping_address,
            order.shipping_pincode,
        )
    ):
        intent.status = "manual_review"
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="paid_order_missing_delivery_address",
            original_hash=None,
            received_hash=payload_hash,
        )
        return
    intent.status = "paid"
    order.status = OrderStatus.PAID
    db.add(
        OutboxEvent(topic="order.paid", aggregate_id=order.id, payload={"order_id": str(order.id)})
    )


def _process_refund(db, order, intent, data, event_id, payload_hash):
    refund_data = data.get("refund")
    if not isinstance(refund_data, dict):
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="malformed_refund_event",
            original_hash=None,
            received_hash=payload_hash,
        )
        return
    refund = db.scalar(
        select(PaymentRefund)
        .where(PaymentRefund.provider_refund_id == str(refund_data.get("refund_id", "")))
        .with_for_update()
    )
    if not refund or refund.order_id != order.id or refund.payment_intent_id != intent.id:
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="unknown_refund_reference",
            original_hash=None,
            received_hash=payload_hash,
        )
        return
    try:
        observed_amount = paise_from_rupees(refund_data["refund_amount"])
        currency = refund_data["refund_currency"]
        provider_status = refund_data["refund_status"]
    except (KeyError, InvalidOperation, TypeError, ValueError):
        refund.status = "manual_review"
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="invalid_refund_evidence",
            original_hash=None,
            received_hash=payload_hash,
            expected_amount=refund.amount_paise,
        )
        return
    if observed_amount != refund.amount_paise or currency != "INR" or refund.currency != "INR":
        refund.status = "manual_review"
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="refund_amount_or_currency_mismatch",
            original_hash=None,
            received_hash=payload_hash,
            expected_amount=refund.amount_paise,
            observed_amount=observed_amount,
            observed_currency=str(currency)[:3] if currency is not None else None,
        )
        return
    status_map = {
        "SUCCESS": "succeeded",
        "CANCELLED": "cancelled",
        "REJECTED": "rejected",
        "PENDING": "pending",
        "PENDING_APPROVAL": "pending_approval",
        "ONHOLD": "on_hold",
    }
    if provider_status not in status_map:
        refund.status = "manual_review"
        return
    refund.status = status_map[provider_status]
    refund.provider_refund_reference = str(refund_data.get("cf_refund_id", "")) or None
    if refund.status == "succeeded":
        db.flush()
        refunded_total = db.scalar(
            select(func.coalesce(func.sum(PaymentRefund.amount_paise), 0)).where(
                PaymentRefund.order_id == order.id, PaymentRefund.status == "succeeded"
            )
        )
        if refunded_total >= order.total_paise:
            order.status = OrderStatus.REFUNDED
            db.add(
                OutboxEvent(
                    topic="order.refunded",
                    aggregate_id=order.id,
                    payload={"order_id": str(order.id)},
                )
            )


def _process_dispute(db, order, intent, event_type, data, event_id, payload_hash):
    dispute_data = data.get("dispute")
    order_details = data.get("order_details")
    if not isinstance(dispute_data, dict) or not isinstance(order_details, dict):
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="malformed_dispute_event",
            original_hash=None,
            received_hash=payload_hash,
        )
        return
    dispute_id = str(dispute_data.get("dispute_id", ""))
    if not dispute_id:
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="missing_dispute_id",
            original_hash=None,
            received_hash=payload_hash,
        )
        return
    try:
        amount = paise_from_rupees(dispute_data["dispute_amount"])
        currency = dispute_data.get("dispute_amount_currency", order_details.get("order_currency"))
    except (KeyError, InvalidOperation, TypeError, ValueError):
        amount, currency = -1, None
    if not 0 < amount <= intent.amount_paise or currency != "INR":
        _add_anomaly(
            db,
            event_id=event_id,
            order_id=order.id,
            reason_code="dispute_amount_or_currency_mismatch",
            original_hash=None,
            received_hash=payload_hash,
            expected_amount=intent.amount_paise,
            observed_amount=amount if amount > 0 else None,
            observed_currency=str(currency)[:3] if currency is not None else None,
        )
        return
    dispute = db.get(PaymentDispute, dispute_id)
    if not dispute:
        dispute = PaymentDispute(
            provider_dispute_id=dispute_id,
            order_id=order.id,
            payment_intent_id=intent.id,
            amount_paise=amount,
            currency="INR",
            reason_code=str(dispute_data.get("reason_code", "unknown"))[:32],
            status="open",
            previous_order_status=order.status.value,
        )
        db.add(dispute)
    if event_type == "DISPUTE_CLOSED":
        provider_status = str(dispute_data.get("dispute_status", "")).upper()
        if "WON" in provider_status:
            dispute.status = "merchant_won"
        elif "LOST" in provider_status:
            dispute.status = "merchant_lost"
            order.status = OrderStatus.REFUNDED
            db.add(
                OutboxEvent(
                    topic="order.chargeback_lost",
                    aggregate_id=order.id,
                    payload={"order_id": str(order.id)},
                )
            )
        else:
            # Unknown terminal values stay open, keeping fulfillment blocked for review.
            dispute.status = "open"
        return
    dispute.status = "open"
    respond_by = dispute_data.get("respond_by")
    if respond_by:
        try:
            dispute.respond_by = parse_provider_time(respond_by)
        except ValueError:
            pass
