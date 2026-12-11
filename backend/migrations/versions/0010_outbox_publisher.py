"""Add leases, retry scheduling and dead-letter state to outbox events."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0010_outbox_publisher"
down_revision = "0009_worker_heartbeats"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if "outbox_events" not in inspector.get_table_names():
        import crowd.models  # noqa: F401
        from crowd.database import Base

        Base.metadata.create_all(bind=bind)
        return

    existing = {column["name"] for column in inspector.get_columns("outbox_events")}
    columns = {
        "attempt_count": sa.Column(
            "attempt_count", sa.Integer(), nullable=False, server_default="0"
        ),
        "next_attempt_at": sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        "lease_token": sa.Column("lease_token", sa.Uuid(), nullable=True),
        "lease_until": sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        "last_error_code": sa.Column("last_error_code", sa.String(length=48), nullable=True),
        "dead_lettered_at": sa.Column(
            "dead_lettered_at", sa.DateTime(timezone=True), nullable=True
        ),
        "queue_message_id": sa.Column("queue_message_id", sa.String(length=120), nullable=True),
    }
    for name, column in columns.items():
        if name not in existing:
            op.add_column("outbox_events", column)
    op.execute(
        "UPDATE outbox_events SET next_attempt_at = COALESCE(next_attempt_at, created_at, now())"
    )
    op.alter_column(
        "outbox_events", "next_attempt_at", nullable=False, server_default=sa.func.now()
    )
    constraints = {item["name"] for item in inspect(bind).get_check_constraints("outbox_events")}
    if "ck_outbox_attempt_count_nonnegative" not in constraints:
        op.create_check_constraint(
            "ck_outbox_attempt_count_nonnegative", "outbox_events", "attempt_count >= 0"
        )
    indexes = {item["name"] for item in inspect(bind).get_indexes("outbox_events")}
    if "ix_outbox_pending_schedule" not in indexes:
        op.create_index(
            "ix_outbox_pending_schedule",
            "outbox_events",
            ["published_at", "dead_lettered_at", "next_attempt_at", "created_at"],
        )


def downgrade():
    bind = op.get_bind()
    if "outbox_events" not in inspect(bind).get_table_names():
        return
    indexes = {item["name"] for item in inspect(bind).get_indexes("outbox_events")}
    if "ix_outbox_pending_schedule" in indexes:
        op.drop_index("ix_outbox_pending_schedule", table_name="outbox_events")
    constraints = {item["name"] for item in inspect(bind).get_check_constraints("outbox_events")}
    if "ck_outbox_attempt_count_nonnegative" in constraints:
        op.drop_constraint("ck_outbox_attempt_count_nonnegative", "outbox_events", type_="check")
    existing = {column["name"] for column in inspect(bind).get_columns("outbox_events")}
    for name in (
        "queue_message_id",
        "dead_lettered_at",
        "last_error_code",
        "lease_until",
        "lease_token",
        "next_attempt_at",
        "attempt_count",
    ):
        if name in existing:
            op.drop_column("outbox_events", name)
