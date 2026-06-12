"""v5: drop old v2 tables central_multipliers and qstar_params.

Changes:
  1. central_multipliers — drop table (v2 artifact).
  2. qstar_params — drop table (replaced by v4 schema).

Revision ID: d1253b174396
Revises: d0253b174395
Create Date: 2026-06-10 21:05:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d1253b174396"
down_revision: str | Sequence[str] | None = "d0253b174395"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS central_multipliers CASCADE")
    op.execute("DROP TABLE IF EXISTS qstar_params CASCADE")


def downgrade() -> None:
    op.create_table("central_multipliers",
        sa.Column("district_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("horizon_days", sa.Integer(), nullable=False),
        sa.Column("multiplier", sa.Float(), nullable=False),
        sa.Column("confidence_tier", sa.String(), nullable=False),
        sa.Column("cap_applied", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.PrimaryKeyConstraint("district_id", "product_id", "horizon_days"),
    )

    op.create_table("qstar_params",
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("safety_factor", sa.Float(), nullable=False, server_default="1.15"),
        sa.Column("n_obs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cv_error", sa.Float(), nullable=True),
        sa.Column("computed_date", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("product_id"),
    )
