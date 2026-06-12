"""v4: align remaining tables to match model definitions.

Changes:
  1. demand_forecasts — rename node_id→upazila_id, forecast_date→period,
     p90_final→F_P90; add v3 quantile/SHAP/agent columns; drop old v1 columns.
  2. graphrag_cache — rename node_id→upazila_id, lift_pct→neighbor_di_mean,
     add neighbor_demand_corr_mean, top_co_demand_corr, event_history;
     drop event_boost, intent_boost.
  3. qstar_params — drop and recreate with product_id PK.
  4. monitoring_imputation_stats — add mu_estimate, sigma_estimate.
  5. pipeline_checkpoints — add metadata_json.
  6. dead_letter_queue — add resolved_at.

Revision ID: d0253b174395
Revises: b3c0d1e2f3a4
Create Date: 2026-06-10 21:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "d0253b174395"
down_revision: str | Sequence[str] | None = "b3c0d1e2f3a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ─── 1. demand_forecasts ──────────────────────────────────
    # Rename columns (preserves data)
    op.alter_column("demand_forecasts", "node_id", new_column_name="upazila_id")
    op.alter_column("demand_forecasts", "forecast_date", new_column_name="period")
    op.alter_column("demand_forecasts", "p90_final", new_column_name="F_P90")

    # Drop old v1/v2 columns
    op.drop_column("demand_forecasts", "base_qty")
    op.drop_column("demand_forecasts", "agent_trust_weight")
    op.drop_column("demand_forecasts", "graphrag_lift")
    op.drop_column("demand_forecasts", "blended_qty")
    op.drop_column("demand_forecasts", "cv_adj_q")
    op.drop_column("demand_forecasts", "model_id")

    # Add v3 quantile columns
    op.add_column("demand_forecasts", sa.Column("F_P50", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("F_P75", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("IW", sa.Float(), nullable=True))

    # Backfill F_P90 from old data, then set not-null
    op.execute('UPDATE demand_forecasts SET "F_P90" = 0 WHERE "F_P90" IS NULL')
    op.alter_column("demand_forecasts", "F_P90", nullable=False)

    # Add SHAP decomposition columns
    op.add_column("demand_forecasts", sa.Column("delta_baseline", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("delta_ts", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("delta_upazila", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("delta_holiday", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("delta_event", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("delta_affinity", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("delta_calendar", sa.Float(), nullable=True))

    # Add agent monitoring columns
    op.add_column("demand_forecasts", sa.Column("agent_participation", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("agent_surge_ratio", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("agent_days_of_cover", sa.Float(), nullable=True))

    # Add cold-start / event-context columns
    op.add_column("demand_forecasts", sa.Column("obs_count", sa.Integer(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("is_cold_start", sa.Boolean(), nullable=True, server_default=sa.text("false")))
    op.add_column("demand_forecasts", sa.Column("active_events", postgresql.JSONB(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("model_version", sa.String(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("generated_at", sa.DateTime(timezone=True), nullable=True))

    # Update PK to reflect renamed columns
    op.drop_constraint("demand_forecasts_pkey", "demand_forecasts", type_="primary")
    op.create_primary_key("demand_forecasts_pkey", "demand_forecasts",
                          ["upazila_id", "product_id", "period", "horizon_days"])

    # ─── 2. graphrag_cache ────────────────────────────────────
    op.alter_column("graphrag_cache", "node_id", new_column_name="upazila_id")

    op.add_column("graphrag_cache", sa.Column("neighbor_di_mean", sa.Float(), nullable=True))
    op.add_column("graphrag_cache", sa.Column("neighbor_demand_corr_mean", sa.Float(), nullable=True))
    op.add_column("graphrag_cache", sa.Column("top_co_demand_corr", sa.Float(), nullable=True))
    op.add_column("graphrag_cache", sa.Column("event_history", postgresql.JSONB(), nullable=True))

    op.drop_column("graphrag_cache", "lift_pct")
    op.drop_column("graphrag_cache", "event_boost")
    op.drop_column("graphrag_cache", "intent_boost")

    # ─── 3. qstar_params ──────────────────────────────────────
    op.drop_table("qstar_params")
    op.create_table("qstar_params",
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("safety_factor", sa.Float(), nullable=False, server_default="1.15"),
        sa.Column("n_obs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cv_error", sa.Float(), nullable=True),
        sa.Column("computed_date", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("product_id"),
    )

    # ─── 4. monitoring_imputation_stats ───────────────────────
    op.add_column("monitoring_imputation_stats", sa.Column("mu_estimate", sa.Float(), nullable=True))
    op.add_column("monitoring_imputation_stats", sa.Column("sigma_estimate", sa.Float(), nullable=True))

    # ─── 5. pipeline_checkpoints ──────────────────────────────
    op.add_column("pipeline_checkpoints", sa.Column("metadata_json", postgresql.JSONB(), nullable=True))

    # ─── 6. dead_letter_queue ─────────────────────────────────
    op.add_column("dead_letter_queue", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # ─── 6. dead_letter_queue ─────────────────────────────────
    op.drop_column("dead_letter_queue", "resolved_at")

    # ─── 5. pipeline_checkpoints ──────────────────────────────
    op.drop_column("pipeline_checkpoints", "metadata_json")

    # ─── 4. monitoring_imputation_stats ───────────────────────
    op.drop_column("monitoring_imputation_stats", "sigma_estimate")
    op.drop_column("monitoring_imputation_stats", "mu_estimate")

    # ─── 3. qstar_params ──────────────────────────────────────
    op.drop_table("qstar_params")
    op.create_table("qstar_params",
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("safety_factor", sa.Float(), nullable=False, server_default="1.15"),
        sa.Column("data_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_date", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("category"),
    )

    # ─── 2. graphrag_cache ────────────────────────────────────
    op.add_column("graphrag_cache", sa.Column("intent_boost", sa.Float(), nullable=True, server_default="0"))
    op.add_column("graphrag_cache", sa.Column("event_boost", sa.Float(), nullable=True, server_default="0"))
    op.add_column("graphrag_cache", sa.Column("lift_pct", sa.Float(), nullable=False, server_default="0"))

    op.drop_column("graphrag_cache", "event_history")
    op.drop_column("graphrag_cache", "top_co_demand_corr")
    op.drop_column("graphrag_cache", "neighbor_demand_corr_mean")
    op.drop_column("graphrag_cache", "neighbor_di_mean")

    op.alter_column("graphrag_cache", "upazila_id", new_column_name="node_id")

    # ─── 1. demand_forecasts ──────────────────────────────────
    # Restore old PK
    op.drop_constraint("demand_forecasts_pkey", "demand_forecasts", type_="primary")

    # Rename back
    op.alter_column("demand_forecasts", "upazila_id", new_column_name="node_id")
    op.alter_column("demand_forecasts", "period", new_column_name="forecast_date")
    op.alter_column("demand_forecasts", "F_P90", new_column_name="p90_final")

    op.create_primary_key("demand_forecasts_pkey", "demand_forecasts",
                          ["node_id", "product_id", "forecast_date", "horizon_days"])

    # Drop new v3 columns
    op.drop_column("demand_forecasts", "generated_at")
    op.drop_column("demand_forecasts", "model_version")
    op.drop_column("demand_forecasts", "active_events")
    op.drop_column("demand_forecasts", "is_cold_start")
    op.drop_column("demand_forecasts", "obs_count")
    op.drop_column("demand_forecasts", "agent_days_of_cover")
    op.drop_column("demand_forecasts", "agent_surge_ratio")
    op.drop_column("demand_forecasts", "agent_participation")
    op.drop_column("demand_forecasts", "delta_calendar")
    op.drop_column("demand_forecasts", "delta_affinity")
    op.drop_column("demand_forecasts", "delta_event")
    op.drop_column("demand_forecasts", "delta_holiday")
    op.drop_column("demand_forecasts", "delta_upazila")
    op.drop_column("demand_forecasts", "delta_ts")
    op.drop_column("demand_forecasts", "delta_baseline")
    op.drop_column("demand_forecasts", "IW")
    op.drop_column("demand_forecasts", "F_P75")
    op.drop_column("demand_forecasts", "F_P50")

    # Restore old v1/v2 columns
    op.add_column("demand_forecasts", sa.Column("model_id", sa.Integer(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("cv_adj_q", sa.Float(), nullable=True))
    op.add_column("demand_forecasts", sa.Column("blended_qty", sa.Float(), nullable=False, server_default="0"))
    op.add_column("demand_forecasts", sa.Column("graphrag_lift", sa.Float(), nullable=True, server_default="0"))
    op.add_column("demand_forecasts", sa.Column("agent_trust_weight", sa.Float(), nullable=True, server_default="0.5"))
    op.add_column("demand_forecasts", sa.Column("base_qty", sa.Float(), nullable=True))
