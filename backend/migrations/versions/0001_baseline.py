"""Baseline schema for CROWD.

This immutable baseline creates the metadata represented by SQLAlchemy models.
Subsequent schema changes must be new incremental Alembic revisions.
"""

import crowd.models  # noqa: F401
from alembic import op
from crowd.database import Base

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    Base.metadata.drop_all(bind=op.get_bind())
