"""Persist the proposed opportunity amount change and its decision."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "client_requests_amount_01"
down_revision = "client_requests_analysis_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    column_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.add_column("client_requests", sa.Column("amount_change", column_type))


def downgrade() -> None:
    op.drop_column("client_requests", "amount_change")
