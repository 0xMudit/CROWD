"""Persist normalized seller KYC state without identity evidence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision = "0003_seller_kyc"
down_revision = "0002_contact_verification"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if not inspector.has_table("seller_verifications"):
        op.create_table(
            "seller_verifications",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False, unique=True),
            sa.Column("provider", sa.String(40), nullable=False, server_default="okyc"),
            sa.Column("provider_session_id", sa.String(128), unique=True),
            sa.Column("status", sa.String(24), nullable=False, server_default="not_started"),
            sa.Column("reason_code", sa.String(64)),
            sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("requested_at", sa.DateTime(timezone=True)),
            sa.Column("expires_at", sa.DateTime(timezone=True)),
            sa.Column("verified_at", sa.DateTime(timezone=True)),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.CheckConstraint(
                "status IN ('not_started', 'pending', 'verified', 'rejected', 'expired', 'provider_timeout', 'manual_review')",
                name="ck_seller_verification_status",
            ),
            sa.CheckConstraint(
                "retry_count >= 0 AND retry_count <= 3", name="ck_seller_verification_retries"
            ),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        )
    inspector = inspect(bind)
    verification_indexes = {item["name"] for item in inspector.get_indexes("seller_verifications")}
    for name, columns in (
        ("ix_seller_verifications_user_id", ["user_id"]),
        ("ix_seller_verifications_provider_session_id", ["provider_session_id"]),
        ("ix_seller_verifications_status", ["status"]),
    ):
        if name not in verification_indexes:
            op.create_index(name, "seller_verifications", columns)
    inspector = inspect(bind)
    if not inspector.has_table("kyc_provider_events"):
        op.create_table(
            "kyc_provider_events",
            sa.Column("event_id", sa.String(128), primary_key=True),
            sa.Column("provider_session_id", sa.String(128), nullable=False),
            sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        )
    event_indexes = {item["name"] for item in inspect(bind).get_indexes("kyc_provider_events")}
    if "ix_kyc_provider_events_provider_session_id" not in event_indexes:
        op.create_index(
            "ix_kyc_provider_events_provider_session_id",
            "kyc_provider_events",
            ["provider_session_id"],
        )


def downgrade():
    op.drop_index("ix_kyc_provider_events_provider_session_id", table_name="kyc_provider_events")
    op.drop_table("kyc_provider_events")
    op.drop_index("ix_seller_verifications_status", table_name="seller_verifications")
    op.drop_index("ix_seller_verifications_provider_session_id", table_name="seller_verifications")
    op.drop_index("ix_seller_verifications_user_id", table_name="seller_verifications")
    op.drop_table("seller_verifications")
