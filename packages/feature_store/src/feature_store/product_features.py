"""Product-level feature extraction utilities."""
import pandas as pd
import structlog
from core.db import get_session
from core.models.layer1_raw import Product
from sqlalchemy import select

logger = structlog.get_logger()


async def fetch_product_features() -> pd.DataFrame:
    async with get_session() as session:
        result = await session.execute(select(Product))
        rows = result.scalars().all()
    data = [
        {
            "product_id": p.product_id,
            "category": p.category or "unknown",
            "base_price": p.base_price,
            "holding_cost": p.holding_cost,
        }
        for p in rows
    ]
    return pd.DataFrame(data)
