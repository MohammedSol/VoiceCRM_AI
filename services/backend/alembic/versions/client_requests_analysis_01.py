"""Store analysis results on client requests."""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "client_requests_analysis_01"
down_revision = "client_requests_kafka_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    analysis_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    op.add_column(
        "client_requests", sa.Column("analysis", analysis_type, nullable=True)
    )


def downgrade() -> None:
    op.drop_column("client_requests", "analysis")
