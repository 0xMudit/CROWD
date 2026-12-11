"""Persist notification preferences, inbox items and channel delivery state."""

from alembic import op
from sqlalchemy import inspect

revision = "0011_notification_delivery"
down_revision = "0010_outbox_publisher"
branch_labels = None
depends_on = None


def upgrade():
    import crowd.models  # noqa: F401
    from crowd.database import Base

    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    for table in (
        "notification_deliveries",
        "notifications",
        "notification_preferences",
        "push_devices",
    ):
        if inspector.has_table(table):
            op.drop_table(table)
