"""Data fetching utilities for the RecSys pipeline."""
import pandas as pd
import structlog
from core.db import get_session
from core.models.layer2_forecasting import FeatureStore
from sqlalchemy import select

logger = structlog.get_logger()


async def fetch_feature_data() -> pd.DataFrame:
    async with get_session() as session:
        query = select(FeatureStore.upazila_id, FeatureStore.product_id, FeatureStore.features)
        result = await session.execute(query)
        rows = result.fetchall()
    data = []
    for row in rows:
        recovered_qty = row.features.get("recovered_qty", 0)
        data.append({
            "node_id": row.upazila_id,
            "product_id": row.product_id,
            "recovered_qty": recovered_qty,
        })
    return pd.DataFrame(data)
