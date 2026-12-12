"""Privacy-safe user interaction events for personalization and analytics."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013_user_events"
down_revision = "0012_marketplace_controls"
branch_labels = None
depends_on = None


def upgrade():
    # 0001 bootstraps the current metadata on an empty database.
    if sa.inspect(op.get_bind()).has_table("user_events"):
        return
    op.create_table(
        "user_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("session_key", sa.String(length=64), nullable=True),
        sa.Column("event_type", sa.String(length=24), nullable=False),
        sa.Column(
            "auction_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("auctions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("query", sa.String(length=120), nullable=True),
        sa.Column(
            "properties",
            postgresql.JSON(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::json"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "event_type IN ('impression','click','search','watch_add','watch_remove','bid','detail_view')",
            name="ck_user_event_type",
        ),
    )
    op.create_index("ix_user_events_user_created", "user_events", ["user_id", "created_at"])
    op.create_index("ix_user_events_type_created", "user_events", ["event_type", "created_at"])
    op.create_index("ix_user_events_auction_created", "user_events", ["auction_id", "created_at"])
    op.create_index("ix_user_events_session_key", "user_events", ["session_key"])
    op.create_index("ix_user_events_event_type", "user_events", ["event_type"])


def downgrade():
    op.drop_index("ix_user_events_event_type", table_name="user_events")
    op.drop_index("ix_user_events_session_key", table_name="user_events")
    op.drop_index("ix_user_events_auction_created", table_name="user_events")
    op.drop_index("ix_user_events_type_created", table_name="user_events")
    op.drop_index("ix_user_events_user_created", table_name="user_events")
    op.drop_table("user_events")
