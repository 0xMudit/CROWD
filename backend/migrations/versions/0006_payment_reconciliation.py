"""Persist payment reconciliation, refunds, and disputes."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision = "0006_payment_reconciliation"
down_revision = "0005_cashfree_payment_intents"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    columns = {c["name"] for c in inspector.get_columns("payment_intents")}
    for name, type_, default in (
        ("buyer_id", postgresql.UUID(as_uuid=True), None),
        ("attempt_number", sa.Integer(), "1"),
        ("checkout_deadline", sa.DateTime(timezone=True), None),
    ):
        if name not in columns:
            op.add_column(
                "payment_intents", sa.Column(name, type_, nullable=True, server_default=default)
            )
    op.execute(
        sa.text(
            "UPDATE payment_intents pi SET buyer_id=o.buyer_id, checkout_deadline=o.payment_deadline FROM orders o WHERE pi.order_id=o.id AND (pi.buyer_id IS NULL OR pi.checkout_deadline IS NULL)"
        )
    )
    op.alter_column(
        "payment_intents", "buyer_id", nullable=False, existing_type=postgresql.UUID(as_uuid=True)
    )
    op.alter_column(
        "payment_intents",
        "attempt_number",
        nullable=False,
        existing_type=sa.Integer(),
        server_default=None,
    )
    op.alter_column(
        "payment_intents",
        "checkout_deadline",
        nullable=False,
        existing_type=sa.DateTime(timezone=True),
    )
    constraints = {c["name"] for c in inspect(bind).get_unique_constraints("payment_intents")}
    if "uq_payment_intents_order_id" in constraints:
        op.drop_constraint("uq_payment_intents_order_id", "payment_intents", type_="unique")
    if "uq_payment_intents_order_attempt" not in constraints:
        op.create_unique_constraint(
            "uq_payment_intents_order_attempt", "payment_intents", ["order_id", "attempt_number"]
        )
    fks = {
        (tuple(f["constrained_columns"]), f["referred_table"])
        for f in inspect(bind).get_foreign_keys("payment_intents")
    }
    if (("buyer_id",), "users") not in fks:
        op.create_foreign_key(
            "fk_payment_intents_buyer_id_users",
            "payment_intents",
            "users",
            ["buyer_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    checks = {c["name"] for c in inspect(bind).get_check_constraints("payment_intents")}
    if "ck_payment_intents_attempt_positive" not in checks:
        op.create_check_constraint(
            "ck_payment_intents_attempt_positive", "payment_intents", "attempt_number > 0"
        )

    event_columns = {c["name"] for c in inspect(bind).get_columns("payment_events")}
    for name in ("payment_intent_id", "provider_payment_id", "provider_refund_id", "payload_hash"):
        if name not in event_columns:
            if name == "payment_intent_id":
                op.add_column(
                    "payment_events",
                    sa.Column(
                        name,
                        postgresql.UUID(as_uuid=True),
                        sa.ForeignKey("payment_intents.id", ondelete="SET NULL"),
                        nullable=True,
                    ),
                )
            else:
                op.add_column(
                    "payment_events",
                    sa.Column(name, sa.String(80 if name != "payload_hash" else 64), nullable=True),
                )
    indexes = {i["name"] for i in inspect(bind).get_indexes("payment_events")}
    for name, col in (
        ("ix_payment_events_payment_intent_id", "payment_intent_id"),
        ("ix_payment_events_provider_payment_id", "provider_payment_id"),
        ("ix_payment_events_provider_refund_id", "provider_refund_id"),
    ):
        if name not in indexes:
            op.create_index(name, "payment_events", [col])

    # The immutable baseline migration creates current metadata on an empty database.
    # create_all is therefore needed for fresh installs; existing installations receive
    # the additive changes above and this call creates only the new tables.
    import crowd.models  # noqa: F401
    from crowd.database import Base

    Base.metadata.create_all(bind=bind)


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    for table in ("payment_disputes", "payment_refunds", "payment_event_anomalies"):
        if inspector.has_table(table):
            op.drop_table(table)
    event_columns = {c["name"] for c in inspect(bind).get_columns("payment_events")}
    for name in ("payment_intent_id", "provider_payment_id", "provider_refund_id", "payload_hash"):
        if name in event_columns:
            if name in {"payment_intent_id", "provider_payment_id", "provider_refund_id"}:
                index = f"ix_payment_events_{name}"
                if index in {i["name"] for i in inspect(bind).get_indexes("payment_events")}:
                    op.drop_index(index, table_name="payment_events")
            op.drop_column("payment_events", name)
    constraints = {c["name"] for c in inspect(bind).get_unique_constraints("payment_intents")}
    if "uq_payment_intents_order_attempt" in constraints:
        op.drop_constraint("uq_payment_intents_order_attempt", "payment_intents", type_="unique")
    checks = {c["name"] for c in inspect(bind).get_check_constraints("payment_intents")}
    if "ck_payment_intents_attempt_positive" in checks:
        op.drop_constraint("ck_payment_intents_attempt_positive", "payment_intents", type_="check")
    foreign_keys = inspect(bind).get_foreign_keys("payment_intents")
    buyer_fks = [fk for fk in foreign_keys if fk["constrained_columns"] == ["buyer_id"]]
    for fk in buyer_fks:
        if fk["name"]:
            op.drop_constraint(fk["name"], "payment_intents", type_="foreignkey")
    op.create_unique_constraint("uq_payment_intents_order_id", "payment_intents", ["order_id"])
    for name in ("buyer_id", "attempt_number", "checkout_deadline"):
        op.drop_column("payment_intents", name)
