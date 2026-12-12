"""Minimal, consent-gated personalization data; no raw requests or monetary amounts."""

from datetime import timedelta

from sqlalchemy import delete, select

from crowd.models import DiscoveryConsent, UserEvent, now_utc


def record_event(
    db, *, event_type, user_id=None, auction_id=None, properties=None, commit=False, **unused
):
    if (
        not user_id
        or not auction_id
        or event_type not in {"watch_add", "watch_remove", "bid", "detail_view"}
    ):
        return
    if (properties or {}).get("replayed"):
        return
    # Lock against consent withdrawal. Refreshes update neither frequency nor recency.
    consent = db.scalar(
        select(DiscoveryConsent).where(DiscoveryConsent.user_id == user_id).with_for_update()
    )
    if not consent:
        return
    now = now_utc()
    kinds = ["watch_add", "watch_remove"] if event_type.startswith("watch") else [event_type]
    existing = db.scalar(
        select(UserEvent)
        .where(
            UserEvent.user_id == user_id,
            UserEvent.auction_id == auction_id,
            UserEvent.event_type.in_(kinds),
        )
        .order_by(UserEvent.created_at.desc())
        .limit(1)
    )
    if (
        existing
        and existing.event_type == event_type
        and existing.created_at > now - timedelta(hours=6)
    ):
        return
    if existing:
        existing.event_type = event_type
        existing.created_at = now
    else:
        db.add(
            UserEvent(user_id=user_id, auction_id=auction_id, event_type=event_type, created_at=now)
        )
    db.flush()
    excess = (
        select(UserEvent.id)
        .where(UserEvent.user_id == user_id)
        .order_by(UserEvent.created_at.desc(), UserEvent.id)
        .offset(200)
    )
    db.execute(
        delete(UserEvent)
        .where(
            UserEvent.user_id == user_id,
            (UserEvent.created_at < now - timedelta(days=30)) | UserEvent.id.in_(excess),
        )
        .execution_options(synchronize_session=False)
    )
    if commit:
        db.commit()
