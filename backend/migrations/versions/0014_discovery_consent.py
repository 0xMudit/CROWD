"""Explicit account consent. Do not use any pre-consent data."""

import sqlalchemy as sa
from alembic import op

revision = "0014_discovery_consent"
down_revision = "0013_user_events"
branch_labels = None
depends_on = None


def upgrade():
    if sa.inspect(op.get_bind()).has_table("discovery_consent"):
        return
    op.create_table(
        "discovery_consent",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_user_events_user_id", "user_events", ["user_id"], if_not_exists=True)
    op.create_index("ix_user_events_created_at", "user_events", ["created_at"], if_not_exists=True)


def downgrade():
    op.drop_index("ix_user_events_created_at", table_name="user_events")
    op.drop_index("ix_user_events_user_id", table_name="user_events")
    op.drop_table("discovery_consent")
