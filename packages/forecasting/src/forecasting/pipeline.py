"""Forecasting pipeline orchestrator."""
import asyncio
import uuid
from datetime import timedelta

import structlog
from core.db import get_session
from core.models.layer2_forecasting import DemandForecast

from forecasting.fetch import fetch_nodes, fetch_training_data
from forecasting.hybrid import calculate_hybrid_forecast
from forecasting.macro import MacroForecaster
from forecasting.neighbor import build_weights_df, calculate_neighbor_trends
from forecasting.parallel import run_local_forecasts

logger = structlog.get_logger()


async def run_forecasting_pipeline(horizon: int = 7):
    logger.info("Starting Forecasting Pipeline")

    data = await fetch_training_data(horizon=horizon)
    if data.train.empty:
        logger.warning("No data found in FeatureStore. Exiting.")
        return

    train_df = data.train
    infer_df = data.inference

    nodes_df = await fetch_nodes()
    train_df = train_df.merge(nodes_df, on="node_id", how="left")
    train_df["district_id"] = train_df["district_id"].fillna("UNKNOWN")

    logger.info("Training Macro XGBoost Model...")
    numeric_cols = train_df.select_dtypes(include="number").columns.tolist()
    if "qty_target" in numeric_cols:
        numeric_cols.remove("qty_target")
    group_cols = ["district_id", "product_id", "date"]
    macro_cols = group_cols + numeric_cols + ["qty_target"]
    macro_df = train_df[macro_cols].groupby(group_cols).mean().reset_index()
    macro_model = MacroForecaster()
    macro_model.train(macro_df)

    # Macro inference: use latest district-level features
    macro_future = (
        macro_df.sort_values("date").groupby(["district_id", "product_id"]).tail(1).copy()
    )
    macro_future["date"] = macro_future["date"] + timedelta(days=horizon)
    macro_future["p90_macro"] = macro_model.predict(macro_future)

    logger.info("Training Local LightGBM Models in parallel...")
    infer_df = infer_df.merge(nodes_df, on="node_id", how="left")
    infer_df["district_id"] = infer_df["district_id"].fillna("UNKNOWN")
    local_future = run_local_forecasts(train_df, infer_df)
    local_future = local_future.merge(nodes_df, on="node_id", how="left")

    logger.info("Applying Hybrid Weight Merge...")
    weights_df = build_weights_df(train_df)
    neighbor_df = calculate_neighbor_trends(local_future)
    hybrid_future = calculate_hybrid_forecast(local_future, macro_future, weights_df, neighbor_df)

    logger.info("Saving Forecasts to PostgreSQL (upsert)...")
    records = hybrid_future.to_dict(orient="records")
    async with get_session() as session:
        for r in records:
            forecast_date = r["date"]
            key = f"{r['node_id']}:{r['product_id']}:{forecast_date}:{horizon}"
            forecast_id = str(uuid.uuid5(uuid.NAMESPACE_URL, key))
            await session.merge(
                DemandForecast(
                    forecast_id=forecast_id,
                    node_id=r["node_id"],
                    product_id=r["product_id"],
                    horizon_days=horizon,
                    forecast_date=forecast_date,
                    p90_final=r["p90_final"],
                    reconciled=False,
                )
            )

    logger.info("Forecasting pipeline complete!")


def main():
    asyncio.run(run_forecasting_pipeline())
