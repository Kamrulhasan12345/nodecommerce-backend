"""Neighbor trend calculation for the hybrid forecast."""
from datetime import date, timedelta

import pandas as pd
import structlog

logger = structlog.get_logger()


def calculate_neighbor_trends(
    local_future: pd.DataFrame,
) -> pd.DataFrame:
    if local_future.empty:
        return pd.DataFrame(columns=["node_id", "avg_p90_trend_7d", "date"])

    node_ids = local_future["node_id"].unique()
    d = local_future["date"].iloc[0]
    logger.warning(
        "neighbor_trends.stub",
        detail=(
            "calculate_neighbor_trends returns 0.0 for all nodes. "
            "Implement real Neo4j SKG NEIGHBOR traversal to compute "
            "avg 7d change in adjacent upazilas."
        ),
        node_count=len(node_ids),
    )
    return pd.DataFrame({
        "node_id": node_ids,
        "avg_p90_trend_7d": 0.0,
        "date": d,
    })


def build_weights_df(df: pd.DataFrame) -> pd.DataFrame:
    weights_df = pd.DataFrame({"node_id": df["node_id"].unique()})
    products = pd.DataFrame({"product_id": df["product_id"].unique()})
    weights_df = weights_df.merge(products, how="cross")
    weights_df["w_local"] = 0.7
    weights_df["w_macro"] = 0.2
    weights_df["w_neighbor"] = 0.1
    return weights_df
