"""Main pipeline orchestrator for the feature store."""
import asyncio

import pandas as pd
import structlog
from core.db import get_session
from core.models.layer1_raw import Transaction
from sqlalchemy import select

from feature_store.calendar import get_bd_calendar_features
from feature_store.ghost import recover_ghost_demand
from feature_store.lags import generate_lag_features
from feature_store.writer import save_features

logger = structlog.get_logger()


async def fetch_transactions() -> pd.DataFrame:
    async with get_session() as session:
        query = select(
            Transaction.seller_node_id.label("node_id"),
            Transaction.product_id,
            Transaction.txn_date.label("date"),
            Transaction.quantity.label("qty"),
        )
        result = await session.execute(query)
        rows = result.fetchall()
    return pd.DataFrame(
        [dict(r._mapping) for r in rows], columns=["node_id", "product_id", "date", "qty"]
    )


async def run_feature_pipeline():
    logger.info("Starting feature_store pipeline")
    df = await fetch_transactions()
    if df.empty:
        logger.warning("No transactions found. Exiting.")
        return
    df["date"] = pd.to_datetime(df["date"]).dt.date
    logger.info("Running IsolationForest for ghost demand recovery...")
    df = recover_ghost_demand(df)
    logger.info("Calculating lag features...")
    df = generate_lag_features(df)
    logger.info("Applying BD calendar mappings...")
    calendar_df = pd.DataFrame(list(df["date"].apply(get_bd_calendar_features)))
    df = pd.concat([df.reset_index(drop=True), calendar_df.reset_index(drop=True)], axis=1)
    logger.info("Saving features to database...")
    await save_features(df)
    logger.info("Feature pipeline complete!")


def main():
    asyncio.run(run_feature_pipeline())
