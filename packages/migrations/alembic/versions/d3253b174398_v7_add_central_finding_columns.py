"""v7: add subtype and extracted_at columns to central_findings.

Changes:
  1. central_findings.subtype — TEXT nullable (for event feature grouping).
  2. central_findings.extracted_at — TIMESTAMPTZ default NOW() (for 90-day lookback).

Revision ID: d3253b174398
Revises: d2253b174397
Create Date: 2026-06-10 23:00:00.000000
"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = "d3253b174398"
down_revision: str | None = "d2253b174397"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("central_findings", sa.Column("subtype", sa.String(), nullable=True))
    op.add_column(
        "central_findings",
        sa.Column("extracted_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("NOW()")),
    )


def downgrade() -> None:
    op.drop_column("central_findings", "extracted_at")
    op.drop_column("central_findings", "subtype")
