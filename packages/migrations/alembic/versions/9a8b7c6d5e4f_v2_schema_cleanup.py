"""v2 schema cleanup — drop 3-tier tables, add hierarchy columns, new tables

Revision ID: 9a8b7c6d5e4f
Revises: a2b1c3d4e5f6
Create Date: 2026-06-10 14:30:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9a8b7c6d5e4f"
down_revision: str | Sequence[str] | None = "a2b1c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ─── 1. DROP old 3-tier forecasting tables ──────────────
    op.drop_table("macro_forecasts")
    op.drop_table("local_forecasts")
    op.drop_table("hybrid_weights")
    op.drop_table("neighbor_trends")
    op.drop_table("adjusted_local_forecasts")
    op.drop_table("local_models")

    # ─── 2. DROP old KG relational tables (now in Neo4j) ───
    op.drop_table("kg_impact_history")
    op.drop_table("kg_event_product_links")
    op.drop_table("kg_seasonal_patterns")
    op.drop_table("kg_past_signals")
    op.drop_table("kg_intents")
    op.drop_table("kg_neighbor_edges")
    op.drop_table("kg_affinity_edges")
    op.drop_table("kg_region_clusters")
    op.drop_table("kg_event_nodes")
    op.drop_table("kg_embeddings")

    # ─── 3. DROP old event tables ───────────────────────────
    op.drop_table("external_events")
    op.drop_table("behavioral_events")

    # ─── 4. ALTER nodes — add hierarchy columns ────────────
    op.add_column("nodes", sa.Column("tier", sa.String(), nullable=True))
    op.execute("UPDATE nodes SET tier = 'local' WHERE tier IS NULL")
    op.alter_column("nodes", "tier", nullable=False)

    op.add_column("nodes", sa.Column("parent_node_id", sa.String(), nullable=True))
    op.create_foreign_key("fk_nodes_parent", "nodes", "nodes", ["parent_node_id"], ["node_id"])

    op.add_column("nodes", sa.Column("district_id", sa.String(), nullable=True))
    op.add_column("nodes", sa.Column("upazila_id", sa.String(), nullable=True))

    op.add_column("nodes", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")))
    op.add_column("nodes", sa.Column("metadata", sa.JSON(), nullable=True))

    # ─── 5. CREATE customers table ──────────────────────────
    op.create_table("customers",
        sa.Column("customer_id", sa.String(), nullable=False),
        sa.Column("upazila_id", sa.String(), nullable=False),
        sa.Column("district_id", sa.String(), nullable=False),
        sa.Column("signup_date", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="active"),
        sa.Column("address_raw", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["upazila_id"], ["nodes.node_id"]),
        sa.PrimaryKeyConstraint("customer_id"),
    )

    # ─── 6. CREATE seller_district_links table ──────────────
    op.create_table("seller_district_links",
        sa.Column("seller_id", sa.String(), nullable=False),
        sa.Column("district_id", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["seller_id"], ["nodes.node_id"]),
        sa.ForeignKeyConstraint(["district_id"], ["nodes.node_id"]),
        sa.PrimaryKeyConstraint("seller_id", "district_id"),
    )

    # ─── 7. CREATE dead_letter_queue table ──────────────────
    op.create_table("dead_letter_queue",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=True),
        sa.Column("product_id", sa.String(), nullable=True),
        sa.Column("payload", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_dlq_created", "dead_letter_queue", ["created_at"])

    # ─── 8. ALTER products — add new columns ────────────────
    op.add_column("products", sa.Column("description", sa.Text(), nullable=True))
    op.add_column("products", sa.Column("image_url", sa.String(), nullable=True))
    op.add_column("products", sa.Column("seasonality_flag", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("products", sa.Column("product_type", sa.String(), nullable=True))

    # ─── 9. ALTER inventory_state — add stockout_flag ──────
    op.add_column("inventory_state", sa.Column("stockout_flag", sa.Boolean(), nullable=True, server_default=sa.text("false")))

    # ─── 10. ALTER transactions — add order_type, customer_id ─
    # Drop old FK constraints
    op.drop_constraint("transactions_buyer_node_id_fkey", "transactions", type_="foreignkey")
    op.drop_constraint("transactions_seller_node_id_fkey", "transactions", type_="foreignkey")

    # Rename columns
    op.alter_column("transactions", "seller_node_id", new_column_name="from_node_id")
    op.alter_column("transactions", "buyer_node_id", new_column_name="to_node_id")

    # Add new columns
    op.add_column("transactions", sa.Column("order_type", sa.String(), nullable=True))
    op.add_column("transactions",
        sa.Column("customer_id", sa.String(), nullable=True))

    # Backfill order_type: if to_node_id is null → sale, else transfer
    op.execute(
        "UPDATE transactions SET order_type = 'transfer' WHERE to_node_id IS NOT NULL AND order_type IS NULL"
    )
    op.execute(
        "UPDATE transactions SET order_type = 'sale' WHERE to_node_id IS NULL AND order_type IS NULL"
    )
    op.alter_column("transactions", "order_type", nullable=False)

    # Add FK constraints
    op.create_foreign_key("fk_transactions_from_node", "transactions", "nodes",
                          ["from_node_id"], ["node_id"])
    op.create_foreign_key("fk_transactions_to_node", "transactions", "nodes",
                          ["to_node_id"], ["node_id"])
    op.create_foreign_key("fk_transactions_customer", "transactions", "customers",
                          ["customer_id"], ["customer_id"])

    # Add CHECK constraint for order_type validity
    op.create_check_constraint(
        "chk_sale_fields",
        "transactions",
        sa.text(
            "(order_type='sale' AND customer_id IS NOT NULL AND from_node_id IS NOT NULL AND to_node_id IS NULL) "
            "OR (order_type='transfer' AND customer_id IS NULL AND from_node_id IS NOT NULL AND to_node_id IS NOT NULL)"
        ),
    )

    # ─── 11. ALTER demand_forecasts — new PK columns ───────
    op.drop_constraint("demand_forecasts_pkey", "demand_forecasts", type_="primary")
    op.drop_column("demand_forecasts", "forecast_id")
    op.add_column("demand_forecasts",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE demand_forecasts SET created_at = NOW() WHERE created_at IS NULL")
    op.alter_column("demand_forecasts", "created_at", nullable=False)

    op.add_column("demand_forecasts",
        sa.Column("model_id", sa.Integer(), nullable=True))

    op.create_primary_key("demand_forecasts_pkey", "demand_forecasts",
                          ["node_id", "product_id", "forecast_date", "horizon_days"])

    # ─── 12. CREATE indexes for new schema ──────────────────
    op.create_index("idx_demand_forecasts_lookup", "demand_forecasts",
                    ["node_id", "product_id", sa.text("forecast_date DESC")])
    op.create_index("idx_demand_forecasts_freshness", "demand_forecasts",
                    [sa.text("forecast_date DESC")])
    op.create_index("idx_nodes_tier", "nodes", ["tier"])
    op.create_index("idx_nodes_district", "nodes", ["district_id"])
    op.create_index("idx_customers_upazila", "customers", ["upazila_id"])


def downgrade() -> None:
    # Reverse demand_forecasts PK change
    op.drop_constraint("demand_forecasts_pkey", "demand_forecasts", type_="primary")
    op.drop_column("demand_forecasts", "model_id")
    op.drop_column("demand_forecasts", "created_at")
    op.add_column("demand_forecasts",
        sa.Column("forecast_id", sa.String(), nullable=True))
    op.execute("UPDATE demand_forecasts SET forecast_id = node_id || '-' || product_id || '-' || forecast_date::text || '-' || horizon_days")
    op.alter_column("demand_forecasts", "forecast_id", nullable=False)
    op.create_primary_key("demand_forecasts_pkey", "demand_forecasts", ["forecast_id"])

    # Reverse transactions
    op.drop_constraint("chk_sale_fields", "transactions", type_="check")
    op.drop_constraint("fk_transactions_customer", "transactions", type_="foreignkey")
    op.drop_constraint("fk_transactions_to_node", "transactions", type_="foreignkey")
    op.drop_constraint("fk_transactions_from_node", "transactions", type_="foreignkey")
    op.drop_column("transactions", "customer_id")
    op.drop_column("transactions", "order_type")
    op.alter_column("transactions", "from_node_id", new_column_name="seller_node_id")
    op.alter_column("transactions", "to_node_id", new_column_name="buyer_node_id")
    op.create_foreign_key("transactions_seller_node_id_fkey", "transactions", "nodes",
                          ["seller_node_id"], ["node_id"])
    op.create_foreign_key("transactions_buyer_node_id_fkey", "transactions", "nodes",
                          ["buyer_node_id"], ["node_id"])

    # Reverse inventory_state
    op.drop_column("inventory_state", "stockout_flag")

    # Reverse products
    op.drop_column("products", "product_type")
    op.drop_column("products", "seasonality_flag")
    op.drop_column("products", "image_url")
    op.drop_column("products", "description")

    # Drop new tables
    op.drop_index("idx_customers_upazila", table_name="customers")
    op.drop_index("idx_nodes_district", table_name="nodes")
    op.drop_index("idx_nodes_tier", table_name="nodes")
    op.drop_index("idx_demand_forecasts_freshness", table_name="demand_forecasts")
    op.drop_index("idx_demand_forecasts_lookup", table_name="demand_forecasts")
    op.drop_index("idx_dlq_created", table_name="dead_letter_queue")
    op.drop_table("dead_letter_queue")
    op.drop_table("seller_district_links")
    op.drop_table("customers")

    # Reverse nodes
    op.drop_constraint("fk_nodes_parent", "nodes", type_="foreignkey")
    op.drop_column("nodes", "metadata")
    op.drop_column("nodes", "is_active")
    op.drop_column("nodes", "upazila_id")
    op.drop_column("nodes", "district_id")
    op.drop_column("nodes", "parent_node_id")
    op.drop_column("nodes", "tier")

    # Re-create old event tables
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

    # Re-create old KG tables
    op.create_table("kg_embeddings",
        sa.Column("entity_id", sa.String(), nullable=False),
        sa.Column("entity_type", sa.String(), nullable=False),
        sa.Column("embedding", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("entity_id"),
    )
    op.create_table("kg_event_nodes",
        sa.Column("event_id", sa.String(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("severity", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_table("kg_region_clusters",
        sa.Column("cluster_id", sa.String(), nullable=False),
        sa.Column("district_id", sa.String(), nullable=False),
        sa.Column("upazila_id", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("cluster_id"),
    )
    op.create_table("kg_affinity_edges",
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("node_id", "product_id"),
    )
    op.create_table("kg_neighbor_edges",
        sa.Column("from_node_id", sa.String(), nullable=False),
        sa.Column("to_node_id", sa.String(), nullable=False),
        sa.Column("distance_km", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("from_node_id", "to_node_id"),
    )
    op.create_table("kg_intents",
        sa.Column("intent_id", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("qty", sa.Float(), nullable=False),
        sa.Column("valid_from", sa.DateTime(), nullable=False),
        sa.Column("valid_to", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("intent_id"),
    )
    op.create_table("kg_past_signals",
        sa.Column("signal_id", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("multiplier", sa.Float(), nullable=False),
        sa.Column("approved", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("signal_id"),
    )
    op.create_table("kg_seasonal_patterns",
        sa.Column("pattern_id", sa.String(), nullable=False),
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("cycle_type", sa.String(), nullable=False),
        sa.Column("cycle_value", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("pattern_id"),
    )
    op.create_table("kg_event_product_links",
        sa.Column("event_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("magnitude", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("event_id", "product_id"),
    )
    op.create_table("kg_impact_history",
        sa.Column("history_id", sa.String(), nullable=False),
        sa.Column("event_id", sa.String(), nullable=False),
        sa.Column("observed_multiplier", sa.Float(), nullable=False),
        sa.Column("p90_lift", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("history_id"),
    )

    # Re-create old 3-tier tables
    op.create_table("local_models",
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("model_artifacts", sa.JSON(), nullable=False),
        sa.Column("last_trained", sa.DateTime(), nullable=False),
        sa.Column("mae_local", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("node_id", "product_id"),
    )
    op.create_table("adjusted_local_forecasts",
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("p90_local_base", sa.Float(), nullable=False),
        sa.Column("residual_signal", sa.Float(), nullable=False),
        sa.Column("p90_local_adj", sa.Float(), nullable=False),
        sa.Column("macro_collision_checked", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("node_id", "product_id"),
    )
    op.create_table("neighbor_trends",
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("district_id", sa.String(), nullable=False),
        sa.Column("avg_p90_trend_7d", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("node_id", "district_id"),
    )
    op.create_table("hybrid_weights",
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("w_local", sa.Float(), nullable=False),
        sa.Column("w_neighbor", sa.Float(), nullable=False),
        sa.Column("w_macro", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("node_id", "product_id"),
    )
    op.create_table("local_forecasts",
        sa.Column("node_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("forecast_date", sa.Date(), nullable=False),
        sa.Column("p90_local", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("node_id", "product_id", "forecast_date"),
    )
    op.create_table("macro_forecasts",
        sa.Column("district_id", sa.String(), nullable=False),
        sa.Column("product_id", sa.String(), nullable=False),
        sa.Column("forecast_date", sa.Date(), nullable=False),
        sa.Column("p90_macro", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("district_id", "product_id", "forecast_date"),
    )
