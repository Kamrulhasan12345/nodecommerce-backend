"""v8: add safety_factor column to products — q* P75 allocation ratio.

Changes:
  1. products.safety_factor — REAL default 1.0 (q* = P75, calibrated quarterly).

Revision ID: d4253b174399
Revises: d3253b174398
Create Date: 2026-06-10 23:30:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "d4253b174399"
down_revision: str | None = "d3253b174398"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "products",
        sa.Column("safety_factor", sa.Float(), nullable=False, server_default=sa.text("1.0")),
    )


def downgrade() -> None:
    op.drop_column("products", "safety_factor")
