"""v6: drop v2 spike/retrigger tables — replaced by EKG ActiveEvent nodes.

Changes:
  1. central_spike_detections — drop table (v2 artifact).
  2. forecast_retriggers — drop table (v2 artifact).

Revision ID: d2253b174397
Revises: d1253b174396
Create Date: 2026-06-10 22:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "d2253b174397"
down_revision: str | None = "d1253b174396"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table("central_spike_detections", if_exists=True)
    op.drop_table("forecast_retriggers", if_exists=True)


def downgrade() -> None:
    op.create_table(
        "central_spike_detections",
        sa.Column("event_node_id", sa.String(), nullable=False),
        sa.Column("z_score", sa.Float(), nullable=False),
        sa.Column("threshold", sa.Float(), nullable=False),
        sa.Column("is_spike", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.PrimaryKeyConstraint("event_node_id"),
    )
    op.create_table(
        "forecast_retriggers",
        sa.Column("spike_id", sa.String(), nullable=False),
        sa.Column("affected_nodes", sa.JSON(), nullable=False),
        sa.Column("affected_products", sa.JSON(), nullable=False),
        sa.Column("processed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.PrimaryKeyConstraint("spike_id"),
    )
