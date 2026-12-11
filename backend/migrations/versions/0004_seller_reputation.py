"""Add transaction-backed seller ratings and moderated reports."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision = "0004_seller_reputation"
down_revision = "0003_seller_kyc"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    if "is_moderator" not in user_columns:
        op.add_column(
            "users",
            sa.Column("is_moderator", sa.Boolean(), nullable=False, server_default=sa.false()),
        )
    if not inspector.has_table("seller_reviews"):
        op.create_table(
            "seller_reviews",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("order_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("seller_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("buyer_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("rating", sa.Integer(), nullable=False),
            sa.Column("review_text", sa.String(1000), nullable=False, server_default=""),
            sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column("moderated_at", sa.DateTime(timezone=True)),
            sa.Column("moderator_id", postgresql.UUID(as_uuid=True)),
            sa.UniqueConstraint("order_id", name="uq_seller_review_order"),
            sa.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_seller_review_rating"),
            sa.CheckConstraint(
                "status IN ('pending', 'published', 'hidden', 'rejected')",
                name="ck_seller_review_status",
            ),
            sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["seller_id"], ["users.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["buyer_id"], ["users.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["moderator_id"], ["users.id"], ondelete="SET NULL"),
        )
    review_indexes = {item["name"] for item in inspect(bind).get_indexes("seller_reviews")}
    for name, columns in (
        ("ix_seller_reviews_seller_id", ["seller_id"]),
        ("ix_seller_reviews_buyer_id", ["buyer_id"]),
        ("ix_seller_reviews_status", ["status"]),
    ):
        if name not in review_indexes:
            op.create_index(name, "seller_reviews", columns)
    if not inspect(bind).has_table("seller_review_reports"):
        op.create_table(
            "seller_review_reports",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("review_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("reporter_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("reason_code", sa.String(24), nullable=False),
            sa.Column("details", sa.String(300), nullable=False, server_default=""),
            sa.Column("status", sa.String(16), nullable=False, server_default="open"),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            ),
            sa.Column("resolved_at", sa.DateTime(timezone=True)),
            sa.Column("moderator_id", postgresql.UUID(as_uuid=True)),
            sa.UniqueConstraint(
                "review_id", "reporter_id", name="uq_seller_review_report_reporter"
            ),
            sa.CheckConstraint(
                "status IN ('open', 'resolved', 'dismissed')", name="ck_seller_review_report_status"
            ),
            sa.ForeignKeyConstraint(["review_id"], ["seller_reviews.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["reporter_id"], ["users.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["moderator_id"], ["users.id"], ondelete="SET NULL"),
        )
    report_indexes = {item["name"] for item in inspect(bind).get_indexes("seller_review_reports")}
    for name, columns in (
        ("ix_seller_review_reports_review_id", ["review_id"]),
        ("ix_seller_review_reports_reporter_id", ["reporter_id"]),
        ("ix_seller_review_reports_status", ["status"]),
    ):
        if name not in report_indexes:
            op.create_index(name, "seller_review_reports", columns)


def downgrade():
    op.drop_index("ix_seller_review_reports_status", table_name="seller_review_reports")
    op.drop_index("ix_seller_review_reports_reporter_id", table_name="seller_review_reports")
    op.drop_index("ix_seller_review_reports_review_id", table_name="seller_review_reports")
    op.drop_table("seller_review_reports")
    op.drop_index("ix_seller_reviews_status", table_name="seller_reviews")
    op.drop_index("ix_seller_reviews_buyer_id", table_name="seller_reviews")
    op.drop_index("ix_seller_reviews_seller_id", table_name="seller_reviews")
    op.drop_table("seller_reviews")
    op.drop_column("users", "is_moderator")
