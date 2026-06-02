"""Database writer for computed features."""
import pandas as pd
import structlog
from core.db import get_session
from core.models.layer2_forecasting import FeatureStore

logger = structlog.get_logger()


async def save_features(df: pd.DataFrame):
    records = df.to_dict(orient="records")
    async with get_session() as session:
        for r in records:
            features_dict = {
                "recovered_qty": r.get("recovered_qty", 0),
                "is_ghost": bool(r.get("is_ghost", False)),
                "qty_lag_7d_mean": r.get("qty_lag_7d_mean", 0),
                "qty_lag_14d_mean": r.get("qty_lag_14d_mean", 0),
                "qty_lag_28d_mean": r.get("qty_lag_28d_mean", 0),
                "qty_lag_7d_sum": r.get("qty_lag_7d_sum", 0),
                "qty_lag_14d_sum": r.get("qty_lag_14d_sum", 0),
                "qty_lag_28d_sum": r.get("qty_lag_28d_sum", 0),
                "is_ramadan": r.get("is_ramadan", 0),
                "is_pahela_baishakh": r.get("is_pahela_baishakh", 0),
                "days_to_eid_fitr": r.get("days_to_eid_fitr", 30),
                "days_to_eid_adha": r.get("days_to_eid_adha", 30),
                "is_boro_harvest": r.get("is_boro_harvest", 0),
                "is_aus_harvest": r.get("is_aus_harvest", 0),
                "is_aman_harvest": r.get("is_aman_harvest", 0),
            }
            feature_row = FeatureStore(
                node_id=r["node_id"],
                product_id=r["product_id"],
                date=r["date"],
                features=features_dict,
            )
            await session.merge(feature_row)
