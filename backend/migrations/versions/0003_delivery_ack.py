"""Recipient acknowledgement on notification deliveries.

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("notification_deliveries") as batch:
        batch.add_column(sa.Column("ack_status", sa.String(length=16), nullable=True))
        batch.add_column(sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_index("ix_delivery_provider_msg", ["provider_message_id"])


def downgrade() -> None:
    with op.batch_alter_table("notification_deliveries") as batch:
        batch.drop_index("ix_delivery_provider_msg")
        batch.drop_column("acknowledged_at")
        batch.drop_column("ack_status")
