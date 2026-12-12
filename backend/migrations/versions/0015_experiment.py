"""First served recommendation slate for consenting accounts."""

import sqlalchemy as sa
from alembic import op

revision = "0015_experiment"
down_revision = "0014_discovery_consent"
branch_labels = None
depends_on = None


def upgrade():
    existing = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("discovery_consent")}
    for name, kind in [
        ("variant", sa.String(12)),
        ("served_at", sa.DateTime(timezone=True)),
        ("opened_at", sa.DateTime(timezone=True)),
        ("served_ids", sa.JSON()),
    ]:
        if name not in existing:
            op.add_column("discovery_consent", sa.Column(name, kind, nullable=True))


def downgrade():
    for name in ("variant", "served_at", "opened_at", "served_ids"):
        op.drop_column("discovery_consent", name)
