"""Persist shipment records and tamper-evident carrier event history."""

from alembic import op
from sqlalchemy import inspect

revision = "0008_shipment_tracking"
down_revision = "0007_checkout_price_breakdown"
branch_labels = None
depends_on = None


def upgrade():
    import crowd.models  # noqa: F401
    from crowd.database import Base

    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if inspector.has_table("shipment_events"):
        op.drop_table("shipment_events")
    if inspector.has_table("order_shipments"):
        op.drop_table("order_shipments")
