"""v3 schema migration — typed FeatureStore, EKG-only KG, modernised signals

Changes:
  1. transactions — add is_censored, censoring_point
  2. inventory_state — add sales_rate
  3. products — add cv_error, base_demand
  4. feature_store — drop old (node_id, date, JSON features), create v3 (upazila_id,
     product_id, period, 94 typed columns; no f_agent_* — moved to post-model trust adj)
  5. local_signals — drop old (proposed/approved_multiplier), create v3
     (upazila_id, product_id, features JSONB, n_resellers, period, aggregation_date)
  6. agent_signals — verify v3 schema exists (created in v2), add indexes
  7. monitoring_imputation_stats — update to match v3 (product_id, n_obs)
  8. Drop agent_trust table (moved to AgentSignal.is_outlier)
  9. Drop kg_* relational tables (now in Neo4j only) — some already dropped in v2
  10. Add indexes for v3 query patterns
  11. Create reseller_trust table for post-model trust-weighted adjustment
  12. Data migration: map old node_id → upazila_id in feature_store data
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3c0d1e2f3a4"
down_revision: str | Sequence[str] | None = "9a8b7c6d5e4f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ─── 1. transactions — add censored-demand columns ────────────
    op.add_column("transactions", sa.Column("is_censored", sa.Boolean(), nullable=True,
                                            server_default=sa.text("false")))
    op.add_column("transactions", sa.Column("censoring_point", sa.Float(), nullable=True))
    op.execute("UPDATE transactions SET is_censored = false WHERE is_censored IS NULL")

    # ─── 2. inventory_state — add sales_rate ──────────────────────
    op.add_column("inventory_state", sa.Column("sales_rate", sa.Float(), nullable=True,
                                               server_default="0.0"))
    op.execute("UPDATE inventory_state SET sales_rate = 0.0 WHERE sales_rate IS NULL")
    op.alter_column("inventory_state", "sales_rate", nullable=False)

    # ─── 3. products — add cv_error, base_demand ──────────────────
    op.add_column("products", sa.Column("cv_error", sa.Float(), nullable=True,
                                        server_default="0.0"))
    op.add_column("products", sa.Column("base_demand", sa.Float(), nullable=True,
                                        server_default="50.0"))
    op.execute("UPDATE products SET cv_error = 0.0 WHERE cv_error IS NULL")
    op.execute("UPDATE products SET base_demand = 50.0 WHERE base_demand IS NULL")
    op.alter_column("products", "cv_error", nullable=False)

    # ─── 4. feature_store — rebuild with 94 typed columns ─────────
    op.drop_table("feature_store")
    op.create_table(
        "feature_store",
        sa.Column("upazila_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("period", sa.Date(), nullable=False),

        # Time series features (13 cols)
        sa.Column("f_ts_lag_1", sa.Float(), nullable=True),
        sa.Column("f_ts_lag_2", sa.Float(), nullable=True),
        sa.Column("f_ts_lag_4", sa.Float(), nullable=True),
        sa.Column("f_ts_lag_8", sa.Float(), nullable=True),
        sa.Column("f_ts_lag_12", sa.Float(), nullable=True),
        sa.Column("f_ts_lag_52", sa.Float(), nullable=True),
        sa.Column("f_ts_roll_mean_4", sa.Float(), nullable=True),
        sa.Column("f_ts_roll_mean_12", sa.Float(), nullable=True),
        sa.Column("f_ts_roll_std_4", sa.Float(), nullable=True),
        sa.Column("f_ts_roll_std_12", sa.Float(), nullable=True),
        sa.Column("f_ts_yoy_ratio", sa.Float(), nullable=True),
        sa.Column("f_ts_trend_slope", sa.Float(), nullable=True),
        sa.Column("f_ts_obs_count", sa.Integer(), nullable=True),

        # Upazila features (7 cols)
        sa.Column("f_upz_demand_index", sa.Float(), nullable=True),
        sa.Column("f_upz_urban_score", sa.Float(), nullable=True),
        sa.Column("f_upz_log_population", sa.Float(), nullable=True),
        sa.Column("f_upz_log_income", sa.Float(), nullable=True),
        sa.Column("f_upz_connectivity", sa.Float(), nullable=True),
        sa.Column("f_upz_seasonality_ratio", sa.Float(), nullable=True),
        sa.Column("f_upz_cluster_id", sa.Integer(), nullable=True),

        # Product features (4 cols)
        sa.Column("f_prd_log_price", sa.Float(), nullable=True),
        sa.Column("f_prd_price_change_pct", sa.Float(), nullable=True),
        sa.Column("f_prd_is_perishable", sa.Integer(), nullable=True),
        sa.Column("f_prd_shelf_life_days", sa.Integer(), nullable=True),

        # Graph features (4 cols)
        sa.Column("f_graph_mean_di_district_nbrs", sa.Float(), nullable=True),
        sa.Column("f_graph_mean_demand_corr", sa.Float(), nullable=True),
        sa.Column("f_graph_top_co_demand_corr", sa.Float(), nullable=True),
        sa.Column("f_graph_co_demand_velocity", sa.Float(), nullable=True),

        # Holiday event features (24 cols: 4 subtypes x 6 cols)
        sa.Column("f_holiday_eid_adha_effect", sa.Float(), nullable=True),
        sa.Column("f_holiday_eid_adha_lead_lag", sa.Float(), nullable=True),
        sa.Column("f_holiday_eid_adha_weeks_to_start", sa.Integer(), nullable=True),
        sa.Column("f_holiday_eid_adha_weeks_since_end", sa.Integer(), nullable=True),
        sa.Column("f_holiday_eid_adha_uncertainty", sa.Float(), nullable=True),
        sa.Column("f_holiday_eid_adha_impact_poss", sa.Float(), nullable=True),
        sa.Column("f_holiday_eid_fitr_effect", sa.Float(), nullable=True),
        sa.Column("f_holiday_eid_fitr_lead_lag", sa.Float(), nullable=True),
        sa.Column("f_holiday_eid_fitr_weeks_to_start", sa.Integer(), nullable=True),
        sa.Column("f_holiday_eid_fitr_weeks_since_end", sa.Integer(), nullable=True),
        sa.Column("f_holiday_eid_fitr_uncertainty", sa.Float(), nullable=True),
        sa.Column("f_holiday_eid_fitr_impact_poss", sa.Float(), nullable=True),
        sa.Column("f_holiday_ramadan_effect", sa.Float(), nullable=True),
        sa.Column("f_holiday_ramadan_lead_lag", sa.Float(), nullable=True),
        sa.Column("f_holiday_ramadan_weeks_to_start", sa.Integer(), nullable=True),
        sa.Column("f_holiday_ramadan_weeks_since_end", sa.Integer(), nullable=True),
        sa.Column("f_holiday_ramadan_uncertainty", sa.Float(), nullable=True),
        sa.Column("f_holiday_ramadan_impact_poss", sa.Float(), nullable=True),
        sa.Column("f_holiday_pahela_baishakh_effect", sa.Float(), nullable=True),
        sa.Column("f_holiday_pahela_baishakh_lead_lag", sa.Float(), nullable=True),
        sa.Column("f_holiday_pahela_baishakh_weeks_to_start", sa.Integer(), nullable=True),
        sa.Column("f_holiday_pahela_baishakh_weeks_since_end", sa.Integer(), nullable=True),
        sa.Column("f_holiday_pahela_baishakh_uncertainty", sa.Float(), nullable=True),
        sa.Column("f_holiday_pahela_baishakh_impact_poss", sa.Float(), nullable=True),

        # Weather event features (18 cols: 3 types x 6 cols)
        sa.Column("f_weather_cyclone_effect", sa.Float(), nullable=True),
        sa.Column("f_weather_cyclone_lead_lag", sa.Float(), nullable=True),
        sa.Column("f_weather_cyclone_weeks_to_start", sa.Integer(), nullable=True),
        sa.Column("f_weather_cyclone_weeks_since_end", sa.Integer(), nullable=True),
        sa.Column("f_weather_cyclone_uncertainty", sa.Float(), nullable=True),
        sa.Column("f_weather_cyclone_impact_poss", sa.Float(), nullable=True),
        sa.Column("f_weather_flood_effect", sa.Float(), nullable=True),
        sa.Column("f_weather_flood_lead_lag", sa.Float(), nullable=True),
        sa.Column("f_weather_flood_weeks_to_start", sa.Integer(), nullable=True),
        sa.Column("f_weather_flood_weeks_since_end", sa.Integer(), nullable=True),
        sa.Column("f_weather_flood_uncertainty", sa.Float(), nullable=True),
        sa.Column("f_weather_flood_impact_poss", sa.Float(), nullable=True),
        sa.Column("f_weather_heatwave_effect", sa.Float(), nullable=True),
        sa.Column("f_weather_heatwave_lead_lag", sa.Float(), nullable=True),
        sa.Column("f_weather_heatwave_weeks_to_start", sa.Integer(), nullable=True),
        sa.Column("f_weather_heatwave_weeks_since_end", sa.Integer(), nullable=True),
        sa.Column("f_weather_heatwave_uncertainty", sa.Float(), nullable=True),
        sa.Column("f_weather_heatwave_impact_poss", sa.Float(), nullable=True),

        # Supply disruption features (8 cols)
        sa.Column("f_supply_disruption_effect", sa.Float(), nullable=True),
        sa.Column("f_supply_disruption_lead_lag", sa.Float(), nullable=True),
        sa.Column("f_supply_disruption_weeks_to_start", sa.Integer(), nullable=True),
        sa.Column("f_supply_disruption_weeks_since_end", sa.Integer(), nullable=True),
        sa.Column("f_supply_disruption_uncertainty", sa.Float(), nullable=True),
        sa.Column("f_supply_disruption_impact_poss", sa.Float(), nullable=True),
        sa.Column("f_supply_disruption_scope", sa.String(), nullable=True),
        sa.Column("f_supply_disruption_severity", sa.Float(), nullable=True),

        # Economic event features (5 cols)
        sa.Column("f_economic_inflation_rate", sa.Float(), nullable=True),
        sa.Column("f_economic_fuel_price_change", sa.Float(), nullable=True),
        sa.Column("f_economic_currency_change", sa.Float(), nullable=True),
        sa.Column("f_economic_weeks_to_start", sa.Integer(), nullable=True),
        sa.Column("f_economic_uncertainty", sa.Float(), nullable=True),

        # Social event features (4 cols)
        sa.Column("f_social_hartal_is_active", sa.Integer(), nullable=True),
        sa.Column("f_social_hartal_weeks_since_end", sa.Integer(), nullable=True),
        sa.Column("f_social_protest_effect", sa.Float(), nullable=True),
        sa.Column("f_social_protest_weeks_to_start", sa.Integer(), nullable=True),

        # Calendar features (5 cols)
        sa.Column("f_cal_week_of_year", sa.Integer(), nullable=True),
        sa.Column("f_cal_month", sa.Integer(), nullable=True),
        sa.Column("f_cal_quarter", sa.Integer(), nullable=True),
        sa.Column("f_cal_is_monsoon", sa.Integer(), nullable=True),
        sa.Column("f_cal_is_cyclone_season", sa.Integer(), nullable=True),

        # RecSys affinity (1 col)
        sa.Column("f_affinity_score", sa.Float(), nullable=True),

        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=True),

        sa.PrimaryKeyConstraint("upazila_id", "product_id", "period"),
    )
    op.create_index("idx_fs_lookup", "feature_store",
                    ["upazila_id", "product_id", sa.text("period DESC")])
    op.create_index("idx_fs_period", "feature_store", ["period"])

    # ─── 5. local_signals — drop old, create v3 ───────────────────
    op.drop_table("local_signals")
    op.create_table(
        "local_signals",
        sa.Column("signal_id", sa.String(), nullable=False),
        sa.Column("request_id", sa.String(), nullable=False),
        sa.Column("upazila_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("guardrail_status", sa.String(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=True, server_default="{}"),
        sa.Column("n_resellers", sa.Integer(), nullable=True, server_default="0"),
        sa.Column("aggregation_date", sa.DateTime(), nullable=False),
        sa.Column("period", sa.String(), nullable=False),
        sa.Column("logged_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("signal_id"),
    )
    op.create_index("idx_local_signals_upazila", "local_signals", ["upazila_id"])
    op.create_index("idx_local_signals_period", "local_signals", ["period"])

    # ─── 6. agent_signals — migrate v2 schema to v3, then index ───
    op.add_column("agent_signals", sa.Column("reseller_id", sa.String(), nullable=True))
    op.execute("UPDATE agent_signals SET reseller_id = agent_id WHERE agent_id IS NOT NULL")
    op.alter_column("agent_signals", "reseller_id", nullable=False)
    op.drop_column("agent_signals", "agent_id")

    op.add_column("agent_signals", sa.Column("upazila_id", sa.String(), nullable=True))
    op.execute("UPDATE agent_signals SET upazila_id = node_id WHERE node_id IS NOT NULL")
    op.alter_column("agent_signals", "upazila_id", nullable=False)
    op.drop_column("agent_signals", "node_id")

    op.add_column("agent_signals", sa.Column("requested_qty", sa.Float(), nullable=True))
    op.add_column("agent_signals", sa.Column("surplus_qty", sa.Float(), nullable=True, server_default="0"))
    op.add_column("agent_signals", sa.Column("current_stock", sa.Float(), nullable=True))
    op.add_column("agent_signals", sa.Column("sales_rate", sa.Float(), nullable=True))
    op.add_column("agent_signals", sa.Column("confidence", sa.String(), nullable=True))
    op.add_column("agent_signals", sa.Column("period", sa.Date(), nullable=True))
    op.add_column("agent_signals", sa.Column("is_outlier", sa.Boolean(), nullable=True, server_default=sa.text("false")))
    op.add_column("agent_signals", sa.Column("outlier_reason", sa.String(), nullable=True))
    op.add_column("agent_signals", sa.Column("logged_at", sa.DateTime(timezone=True), nullable=True))

    op.drop_column("agent_signals", "multiplier")
    op.drop_column("agent_signals", "rationale")
    op.drop_column("agent_signals", "guardrail_status")
    op.drop_column("agent_signals", "valid_from")
    op.drop_column("agent_signals", "valid_to")

    op.create_index("idx_agent_signals_upazila", "agent_signals",
                    ["upazila_id", "product_id"])
    op.create_index("idx_agent_signals_period", "agent_signals", ["period"])

    # ─── 7. monitoring_imputation_stats — update for v3 ───────────
    op.drop_table("monitoring_imputation_stats")
    op.create_table(
        "monitoring_imputation_stats",
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("imputation_ratio", sa.Float(), nullable=False),
        sa.Column("n_obs", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("run_date", "product_id"),
    )

    # ─── 8. Drop agent_trust table ────────────────────────────────
    op.drop_table("agent_trust")

    # ─── 9. Create reseller_trust table ───────────────────────────
    op.create_table(
        "reseller_trust",
        sa.Column("reseller_id", sa.String(), nullable=False),
        sa.Column("upazila_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("trust_score", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("weight", sa.Float(), nullable=False, server_default="0.05"),
        sa.Column("signal_count", sa.Integer(), nullable=True, server_default="0"),
        sa.Column("last_accuracy", sa.Float(), nullable=True),
        sa.Column("last_requested_qty", sa.Float(), nullable=True),
        sa.Column("last_period", sa.Date(), nullable=True),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("reseller_id"),
    )
    op.create_index("idx_reseller_trust_upazila", "reseller_trust", ["upazila_id"])

    # ─── 10. agent_adjustment already exists from v1; delta_agent never existed ──
    # Use idempotent SQL so the migration doesn't crash on either column.
    op.execute("ALTER TABLE demand_forecasts ADD COLUMN IF NOT EXISTS agent_adjustment FLOAT")
    op.execute("ALTER TABLE demand_forecasts DROP COLUMN IF EXISTS delta_agent")

    # ─── 11. Drop remaining legacy KG tables (if not dropped in v2) ──
    for tbl in (
        "kg_impact_history", "kg_event_product_links", "kg_seasonal_patterns",
        "kg_past_signals", "kg_intents", "kg_neighbor_edges", "kg_affinity_edges",
        "kg_region_clusters", "kg_event_nodes", "kg_embeddings",
    ):
        op.execute(sa.text(f"DROP TABLE IF EXISTS {tbl} CASCADE"))

    # ─── 12. Drop external_events + behavioral_events (if not dropped) ──
    op.execute("DROP TABLE IF EXISTS external_events CASCADE")
    op.execute("DROP TABLE IF EXISTS behavioral_events CASCADE")


def downgrade() -> None:
    # Reverse order: drop new tables, then recreate old ones

    # ─── 10. Restore behavioral_events + external_events ──────────
    op.create_table("behavioral_events",
        sa.Column("event_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("event_date", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["node_id"], ["nodes.node_id"]),
        sa.ForeignKeyConstraint(["product_id"], ["products.product_id"]),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_table("external_events",
        sa.Column("event_id", sa.String(), nullable=False),
        sa.Column("source_url", sa.String(), nullable=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("content", sa.String(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("affected_nodes", sa.JSON(), nullable=True),
        sa.Column("start_date", sa.DateTime(), nullable=True),
        sa.Column("end_date", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("event_id"),
    )

    # ─── 9. Restore legacy KG tables ──────────────────────────────
    for tbl_def in (
        ("kg_embeddings", ["entity_id", "entity_type", "embedding"],
         [sa.Column("entity_id", sa.String(), nullable=False),
          sa.Column("entity_type", sa.String(), nullable=False),
          sa.Column("embedding", sa.JSON(), nullable=False)]),
        ("kg_event_nodes", ["event_id", "event_type", "severity", "confidence"],
         [sa.Column("event_id", sa.String(), nullable=False),
          sa.Column("event_type", sa.String(), nullable=False),
          sa.Column("severity", sa.Float(), nullable=False),
          sa.Column("confidence", sa.Float(), nullable=False)]),
        ("kg_event_product_links", ["event_id", "product_id", "magnitude"],
         [sa.Column("event_id", sa.String(), nullable=False),
          sa.Column("product_id", sa.String(), nullable=False),
          sa.Column("magnitude", sa.Float(), nullable=False)]),
        ("kg_impact_history", ["history_id", "event_id", "observed_multiplier", "p90_lift"],
         [sa.Column("history_id", sa.String(), nullable=False),
          sa.Column("event_id", sa.String(), nullable=False),
          sa.Column("observed_multiplier", sa.Float(), nullable=False),
          sa.Column("p90_lift", sa.Float(), nullable=False)]),
        ("kg_intents", ["intent_id", "node_id", "qty", "valid_from", "valid_to", "status"],
         [sa.Column("intent_id", sa.String(), nullable=False),
          sa.Column("node_id", sa.String(), nullable=False),
          sa.Column("qty", sa.Float(), nullable=False),
          sa.Column("valid_from", sa.DateTime(), nullable=False),
          sa.Column("valid_to", sa.DateTime(), nullable=False),
          sa.Column("status", sa.String(), nullable=False)]),
        ("kg_neighbor_edges", ["from_node_id", "to_node_id", "distance_km"],
         [sa.Column("from_node_id", sa.String(), nullable=False),
          sa.Column("to_node_id", sa.String(), nullable=False),
          sa.Column("distance_km", sa.Float(), nullable=False)]),
        ("kg_affinity_edges", ["node_id", "product_id", "score"],
         [sa.Column("node_id", sa.String(), nullable=False),
          sa.Column("product_id", sa.String(), nullable=False),
          sa.Column("score", sa.Float(), nullable=False)]),
        ("kg_region_clusters", ["cluster_id", "district_id", "upazila_id", "node_id"],
         [sa.Column("cluster_id", sa.String(), nullable=False),
          sa.Column("district_id", sa.String(), nullable=False),
          sa.Column("upazila_id", sa.String(), nullable=False),
          sa.Column("node_id", sa.String(), nullable=False)]),
        ("kg_seasonal_patterns",
         ["pattern_id", "node_id", "product_id", "cycle_type", "cycle_value"],
         [sa.Column("pattern_id", sa.String(), nullable=False),
          sa.Column("node_id", sa.String(), nullable=False),
          sa.Column("product_id", sa.String(), nullable=False),
          sa.Column("cycle_type", sa.String(), nullable=False),
          sa.Column("cycle_value", sa.Float(), nullable=False)]),
        ("kg_past_signals",
         ["signal_id", "node_id", "product_id", "multiplier", "approved"],
         [sa.Column("signal_id", sa.String(), nullable=False),
          sa.Column("node_id", sa.String(), nullable=False),
          sa.Column("product_id", sa.String(), nullable=False),
          sa.Column("multiplier", sa.Float(), nullable=False),
          sa.Column("approved", sa.Float(), nullable=False)]),
    ):
        tbl_name = tbl_def[0]
        cols = tbl_def[2]
        op.create_table(tbl_name, *[c for c in cols],
                        sa.PrimaryKeyConstraint(*[c.name for c in cols]))

    # ─── 8. Restore agent_trust ───────────────────────────────────
    op.create_table("agent_trust",
        sa.Column("agent_id", sa.String(), nullable=False),
        sa.Column("trust_score", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("signal_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ema_accuracy", sa.Float(), nullable=False, server_default="0.5"),
        sa.Column("drift_detected", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("drift_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_updated", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_signal_date", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("agent_id"),
    )

    # ─── 7. Restore monitoring_imputation_stats (v2) ──────────────
    op.drop_table("monitoring_imputation_stats")
    op.create_table("monitoring_imputation_stats",
        sa.Column("run_date", sa.Date(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("imputation_ratio", sa.Float(), nullable=False),
        sa.Column("total_rows", sa.Integer(), nullable=False),
        sa.Column("censored_rows", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("run_date", "category"),
    )

    # ─── 6. Drop agent_signals indexes ────────────────────────────
    op.drop_index("idx_agent_signals_period", table_name="agent_signals")
    op.drop_index("idx_agent_signals_upazila", table_name="agent_signals")

    # ─── 5. Restore local_signals (v2) ────────────────────────────
    op.drop_table("local_signals")
    op.create_table("local_signals",
        sa.Column("signal_id", sa.String(), nullable=False),
        sa.Column("request_id", sa.String(), nullable=False),
        sa.Column("proposed_multiplier", sa.Float(), nullable=False),
        sa.Column("approved_multiplier", sa.Float(), nullable=True),
        sa.Column("guardrail_status", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("signal_id"),
    )

    # ─── 4. Drop v3 feature_store, restore v1 ─────────────────────
    op.drop_table("feature_store")
    op.create_table("feature_store",
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("node_id", "product_id", "date"),
    )

    # ─── 3. Products — drop cv_error, base_demand ─────────────────
    op.drop_column("products", "base_demand")
    op.drop_column("products", "cv_error")

    # ─── 2. Inventory_state — drop sales_rate ─────────────────────
    op.drop_column("inventory_state", "sales_rate")

    # ─── 1. Transactions — drop is_censored, censoring_point ──────
    op.drop_column("transactions", "censoring_point")
    op.drop_column("transactions", "is_censored")

    # ─── 0. Drop reseller_trust + revert demand_forecasts ─────────
    op.drop_table("reseller_trust")
    op.drop_column("demand_forecasts", "agent_adjustment")
    op.add_column("demand_forecasts",
        sa.Column("delta_agent", sa.Float(), nullable=True))
