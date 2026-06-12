"""Writers for RecSys affinity scores to Postgres and Neo4j."""
from collections import defaultdict
from datetime import date

import pandas as pd
import structlog
from core.db import get_session
from core.models.layer1_raw import Node
from core.models.layer2_forecasting import RecsysScore
from core.neo4j_client import get_neo4j_driver
from sqlalchemy import select

logger = structlog.get_logger()

NEO4J_NODE_LABEL: dict[str, str] = {
    "district": "DistrictNode",
    "upazila": "UpazilaNode",
    "local_reseller": "LocalResellerNode",
}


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
    node_ids = list({r["node_id"] for r in records})
    async with get_session() as db_session:
        result = await db_session.execute(
            select(Node.node_id, Node.tier).where(Node.node_id.in_(node_ids))
        )
        node_tier = {row.node_id: row.tier for row in result}
    by_tier: dict[str, list[dict]] = defaultdict(list)
    for r in records:
        tier = node_tier.get(r["node_id"], "local_reseller")
        label = NEO4J_NODE_LABEL.get(tier, "LocalResellerNode")
        by_tier[label].append(r)
    async with driver.session() as neo4j_session:
        for label, batch in by_tier.items():
            cypher = f"""
            UNWIND $batch AS row
            MERGE (n:{label} {{node_id: row.node_id}})
            MERGE (p:Product {{product_id: row.product_id}})
            MERGE (n)-[rel:AFFINITY]->(p)
            SET rel.score = row.affinity_score,
                rel.score_date = date()
            """
            result = await neo4j_session.run(cypher, batch=batch)
            await result.consume()
