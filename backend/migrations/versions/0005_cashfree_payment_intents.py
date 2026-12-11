"""Persist idempotent hosted payment sessions."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision = "0005_cashfree_payment_intents"
down_revision = "0004_seller_reputation"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table("payment_intents"):
        op.create_table(
            "payment_intents",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("provider", sa.String(length=40), nullable=False),
            sa.Column("provider_order_id", sa.String(length=45), nullable=False),
            sa.Column("amount_paise", sa.Integer(), nullable=False),
            sa.Column("currency", sa.String(length=3), nullable=False, server_default="INR"),
            sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.CheckConstraint("amount_paise > 0", name="ck_payment_intents_amount_positive"),
            sa.CheckConstraint(
                "status IN ('active', 'failed', 'user_dropped', 'paid', 'late_success', 'manual_review')",
                name="ck_payment_intents_status",
            ),
            sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="RESTRICT"),
            sa.UniqueConstraint("order_id", name="uq_payment_intents_order_id"),
            sa.UniqueConstraint("provider_order_id", name="uq_payment_intents_provider_order"),
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("payment_intents")}
    if "ix_payment_intents_status" not in indexes:
        op.create_index("ix_payment_intents_status", "payment_intents", ["status"])


def downgrade():
    op.drop_index("ix_payment_intents_status", table_name="payment_intents")
    op.drop_table("payment_intents")
