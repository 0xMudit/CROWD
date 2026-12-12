"""Persist review state independently of bids and orders."""

import sqlalchemy as sa
from alembic import op

revision = "0012_marketplace_controls"
down_revision = "0011_notification_delivery"
branch_labels = None
depends_on = None


def upgrade():
    from crowd.models import ListingCase, RequestBucket

    bind = op.get_bind()
    if "visibility" not in {c["name"] for c in sa.inspect(bind).get_columns("auctions")}:
        op.add_column(
            "auctions",
            sa.Column("visibility", sa.String(16), nullable=False, server_default="visible"),
        )
    for model in (ListingCase, RequestBucket):
        model.__table__.create(bind, checkfirst=True)


def downgrade():
    op.drop_table("request_buckets")
    op.drop_table("listing_cases")
    op.drop_column("auctions", "visibility")
