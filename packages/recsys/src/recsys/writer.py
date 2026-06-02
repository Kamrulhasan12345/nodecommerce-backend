"""Writers for RecSys affinity scores to Postgres and Neo4j."""
from datetime import date

import pandas as pd
import structlog
from core.db import get_session
from core.models.layer2_forecasting import RecsysScore
from core.neo4j_client import get_neo4j_driver

logger = structlog.get_logger()


async def save_scores_postgres(df: pd.DataFrame):
    records = df.to_dict(orient="records")
    today = date.today()
    async with get_session() as session:
        for r in records:
            score = RecsysScore(
                node_id=r["node_id"],
                product_id=r["product_id"],
                score_date=today,
                affinity_score=r["affinity_score"],
            )
            await session.merge(score)


async def save_scores_neo4j(df: pd.DataFrame):
    driver = await get_neo4j_driver()
    records = df.to_dict(orient="records")
    cypher = """
    UNWIND $batch AS row
    MERGE (n:SellerNode {node_id: row.node_id})
    MERGE (p:Product {product_id: row.product_id})
    MERGE (n)-[rel:AFFINITY]->(p)
    SET rel.score = row.affinity_score,
        rel.score_date = date()
    """
    async with driver.session() as session:
        result = await session.run(cypher, batch=records)
        await result.consume()
