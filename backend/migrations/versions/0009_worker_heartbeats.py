"""Track settlement worker heartbeat and retry health."""

from alembic import op

revision = "0009_worker_heartbeats"
down_revision = "0008_shipment_tracking"
branch_labels = None
depends_on = None


def upgrade():
    import crowd.models  # noqa: F401
    from crowd.database import Base

    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    op.drop_table("worker_heartbeats")
