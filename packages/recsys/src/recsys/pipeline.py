"""RecSys pipeline orchestrator."""
import asyncio

import structlog

from recsys.dataset import fetch_feature_data
from recsys.predict import generate_predictions
from recsys.train import train_model
from recsys.writer import save_scores_neo4j, save_scores_postgres

logger = structlog.get_logger()


async def run_recsys_pipeline():
    logger.info("Starting RecSys Pipeline")
    df = await fetch_feature_data()
    if df.empty:
        logger.warning("No data found in FeatureStore. Run feature-store first. Exiting.")
        return
    model, _matrix = await train_model(df)
    predictions = await generate_predictions(model)
    logger.info("Saving scores to PostgreSQL...")
    await save_scores_postgres(predictions)
    logger.info("Upserting AFFINITY edges to Neo4j...")
    await save_scores_neo4j(predictions)
    logger.info("RecSys pipeline complete!")


def main():
    asyncio.run(run_recsys_pipeline())
