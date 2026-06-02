"""Data fetching utilities for the forecasting pipeline."""
from dataclasses import dataclass

import pandas as pd
import structlog
from core.db import get_session
from core.models.layer1_raw import Node
from core.models.layer2_forecasting import FeatureStore, RecsysScore
from sqlalchemy import select

logger = structlog.get_logger()


@dataclass
class TrainingData:
    train: pd.DataFrame
    inference: pd.DataFrame


async def fetch_nodes() -> pd.DataFrame:
    async with get_session() as session:
        query = select(Node.node_id, Node.district)
        result = await session.execute(query)
        rows = result.fetchall()
    return pd.DataFrame([dict(r._mapping) for r in rows]).rename(
        columns={"district": "district_id"}
    )


async def fetch_training_data(horizon: int = 7) -> TrainingData:
    async with get_session() as session:
        f_query = select(
            FeatureStore.node_id, FeatureStore.product_id, FeatureStore.date, FeatureStore.features
        )
        f_result = await session.execute(f_query)
        f_rows = f_result.fetchall()

        r_query = select(
            RecsysScore.node_id,
            RecsysScore.product_id,
            RecsysScore.score_date,
            RecsysScore.affinity_score,
        )
        r_result = await session.execute(r_query)
        r_rows = r_result.fetchall()

    if not f_rows:
        return TrainingData(train=pd.DataFrame(), inference=pd.DataFrame())

    f_data = []
    for r in f_rows:
        d = {"node_id": r.node_id, "product_id": r.product_id, "date": r.date}
        d.update(r.features)
        f_data.append(d)

    f_df = pd.DataFrame(f_data)

    # Ensure required columns exist — stale rows may miss newer fields
    if "recovered_qty" not in f_df.columns:
        f_df["recovered_qty"] = 0.0

    r_data = [
        {
            "node_id": r.node_id,
            "product_id": r.product_id,
            "date": r.score_date,
            "affinity_score": r.affinity_score,
        }
        for r in r_rows
    ]
    r_df = pd.DataFrame(r_data)

    if not r_df.empty:
        r_df = r_df.drop(columns=["date"]).drop_duplicates(
            subset=["node_id", "product_id"], keep="last"
        )
        df = f_df.merge(r_df, on=["node_id", "product_id"], how="left")
        df["affinity_score"] = df["affinity_score"].fillna(0.0)
    else:
        df = f_df
        df["affinity_score"] = 0.0

    df = df.sort_values(["node_id", "product_id", "date"])

    # Save inference rows: latest features per (node, product) — use for prediction
    inference_df = df.groupby(["node_id", "product_id"]).tail(1).copy()
    inference_df["date"] = inference_df["date"] + pd.Timedelta(days=horizon)

    # Shift target for training: features from D predict demand at D+horizon
    df["qty_target"] = df.groupby(["node_id", "product_id"])["recovered_qty"].transform(
        lambda x: x.shift(-horizon)
    )
    before = len(df)
    df = df.dropna(subset=["qty_target"])
    dropped = before - len(df)
    if dropped:
        logger.info(
            "Shifted target by %d days — dropped %d rows without future target",
            horizon,
            dropped,
        )

    return TrainingData(train=df, inference=inference_df)
