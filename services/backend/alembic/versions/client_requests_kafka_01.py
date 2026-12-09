"""Track Kafka publication for received client requests."""

import sqlalchemy as sa

from alembic import op

revision = "client_requests_kafka_01"
down_revision = "client_requests_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "client_requests",
        sa.Column("kafka_published_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("client_requests", "kafka_published_at")
