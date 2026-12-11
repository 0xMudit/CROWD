"""Snapshot checkout shipping and exact INR order breakdown."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0007_checkout_price_breakdown"
down_revision = "0006_payment_reconciliation"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    auction_cols = {c["name"] for c in inspector.get_columns("auctions")}
    if "shipping_paise" not in auction_cols:
        op.add_column(
            "auctions",
            sa.Column("shipping_paise", sa.Integer(), nullable=False, server_default="0"),
        )

    order_cols = {c["name"] for c in inspect(bind).get_columns("orders")}
    for name in ("item_price_paise", "shipping_paise", "platform_fee_paise", "tax_paise"):
        if name not in order_cols:
            op.add_column(
                "orders", sa.Column(name, sa.Integer(), nullable=True, server_default="0")
            )
    op.execute(
        sa.text(
            "UPDATE orders SET item_price_paise=total_paise, shipping_paise=0, platform_fee_paise=0, tax_paise=0 WHERE item_price_paise IS NULL OR item_price_paise <= 0"
        )
    )
    for name in ("item_price_paise", "shipping_paise", "platform_fee_paise", "tax_paise"):
        op.alter_column(
            "orders", name, nullable=False, server_default=None, existing_type=sa.Integer()
        )

    checks = {c["name"] for c in inspect(bind).get_check_constraints("auctions")}
    if "ck_auction_shipping_nonnegative" not in checks:
        op.create_check_constraint(
            "ck_auction_shipping_nonnegative",
            "auctions",
            "shipping_paise >= 0 AND shipping_paise <= 10000000",
        )
    checks = {c["name"] for c in inspect(bind).get_check_constraints("orders")}
    if "ck_order_price_breakdown" not in checks:
        op.create_check_constraint(
            "ck_order_price_breakdown",
            "orders",
            "item_price_paise > 0 AND shipping_paise >= 0 AND platform_fee_paise >= 0 AND tax_paise >= 0 AND total_paise = item_price_paise + shipping_paise + platform_fee_paise + tax_paise",
        )


def downgrade():
    bind = op.get_bind()
    checks = {c["name"] for c in inspect(bind).get_check_constraints("orders")}
    if "ck_order_price_breakdown" in checks:
        op.drop_constraint("ck_order_price_breakdown", "orders", type_="check")
    checks = {c["name"] for c in inspect(bind).get_check_constraints("auctions")}
    if "ck_auction_shipping_nonnegative" in checks:
        op.drop_constraint("ck_auction_shipping_nonnegative", "auctions", type_="check")
    order_cols = {c["name"] for c in inspect(bind).get_columns("orders")}
    for name in ("tax_paise", "platform_fee_paise", "shipping_paise", "item_price_paise"):
        if name in order_cols:
            op.drop_column("orders", name)
    auction_cols = {c["name"] for c in inspect(bind).get_columns("auctions")}
    if "shipping_paise" in auction_cols:
        op.drop_column("auctions", "shipping_paise")
