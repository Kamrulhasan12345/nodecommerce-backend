"""Node-level feature extraction utilities."""
import pandas as pd
import structlog
from core.db import get_session
from core.models.layer1_raw import Node
from sqlalchemy import select

logger = structlog.get_logger()


async def fetch_node_features() -> pd.DataFrame:
    async with get_session() as session:
        result = await session.execute(select(Node))
        rows = result.scalars().all()
    data = [
        {
            "node_id": n.node_id,
            "tier": n.tier,
            "district_id": n.district_id,
            "capacity": n.capacity or 0.0,
        }
        for n in rows
    ]
    return pd.DataFrame(data)
