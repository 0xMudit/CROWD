"""Add account contact verification state and expiring OTP challenges."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

revision = "0002_contact_verification"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    user_columns = {column["name"] for column in inspector.get_columns("users")}
    if "email_verified_at" not in user_columns:
        op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True)))
    if "phone_verified_at" not in user_columns:
        op.add_column("users", sa.Column("phone_verified_at", sa.DateTime(timezone=True)))
    if not inspector.has_table("verification_challenges"):
        op.create_table(
            "verification_challenges",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("flow_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("channel", sa.String(length=8), nullable=False),
            sa.Column("contact_hash", sa.String(length=64), nullable=False),
            sa.Column("requester_hash", sa.String(length=64), nullable=False),
            sa.Column("code_digest", sa.String(length=64), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("consumed_at", sa.DateTime(timezone=True)),
            sa.CheckConstraint("channel IN ('email', 'phone')", name="ck_verification_channel"),
            sa.CheckConstraint("attempts >= 0 AND attempts <= 5", name="ck_verification_attempts"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        )
        inspector = inspect(bind)
    indexes = {index["name"] for index in inspector.get_indexes("verification_challenges")}
    expected_indexes = {
        "ix_verification_challenges_flow_id": ["flow_id"],
        "ix_verification_challenges_user_id": ["user_id"],
        "ix_verification_challenges_created_at": ["created_at"],
        "ix_verification_flow_channel": ["flow_id", "channel"],
        "ix_verification_contact_created": ["contact_hash", "created_at"],
        "ix_verification_requester_created": ["requester_hash", "created_at"],
    }
    for name, columns in expected_indexes.items():
        if name not in indexes:
            op.create_index(name, "verification_challenges", columns)


def downgrade():
    op.drop_index("ix_verification_challenges_created_at", table_name="verification_challenges")
    op.drop_index("ix_verification_requester_created", table_name="verification_challenges")
    op.drop_index("ix_verification_contact_created", table_name="verification_challenges")
    op.drop_index("ix_verification_flow_channel", table_name="verification_challenges")
    op.drop_index("ix_verification_challenges_user_id", table_name="verification_challenges")
    op.drop_index("ix_verification_challenges_flow_id", table_name="verification_challenges")
    op.drop_table("verification_challenges")
    op.drop_column("users", "phone_verified_at")
    op.drop_column("users", "email_verified_at")
