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
        query = select(Node.node_id, Node.district_id, Node.tier, Node.parent_node_id)
        result = await session.execute(query)
        rows = result.fetchall()
    df = pd.DataFrame([dict(r._mapping) for r in rows])
    if "district_id" in df.columns:
        df = df.rename(columns={"district_id": "district_id"})
    else:
        df["district_id"] = "UNKNOWN"
    return df


async def fetch_training_data(horizon: int = 7) -> TrainingData:
    async with get_session() as session:
        f_result = await session.execute(
            select(FeatureStore)
        )
        f_rows = f_result.scalars().all()

        r_result = await session.execute(
            select(RecsysScore.node_id, RecsysScore.product_id, RecsysScore.score_date, RecsysScore.affinity_score)
        )
        r_rows = r_result.fetchall()

    if not f_rows:
        return TrainingData(train=pd.DataFrame(), inference=pd.DataFrame())

    f_data = []
    for r in f_rows:
        d = {"node_id": r.upazila_id, "product_id": r.product_id, "date": r.period}
        for col in FeatureStore.__table__.columns:
            if col.name in ("upazila_id", "product_id", "period", "computed_at"):
                continue
            val = getattr(r, col.name, None)
            if val is not None:
                d[col.name] = val
        if "f_ts_lag_1" not in d:
            d["f_ts_lag_1"] = 0.0
        f_data.append(d)
    f_df = pd.DataFrame(f_data)

    if "f_ts_lag_1" not in f_df.columns:
        f_df["f_ts_lag_1"] = 0.0
    r_data = [
        {"node_id": r.node_id, "product_id": r.product_id, "date": r.score_date, "affinity_score": r.affinity_score}
        for r in r_rows
    ]
    r_df = pd.DataFrame(r_data)

    if not r_df.empty:
        r_df = r_df.drop(columns=["date"]).drop_duplicates(subset=["node_id", "product_id"], keep="last")
        df = f_df.merge(r_df, on=["node_id", "product_id"], how="left")
        df["affinity_score"] = df["affinity_score"].fillna(0.0)
    else:
        df = f_df
        df["affinity_score"] = 0.0

    df = df.sort_values(["node_id", "product_id", "date"])
    inference_df = df.groupby(["node_id", "product_id"]).tail(1).copy()
    inference_df["date"] = inference_df["date"] + pd.Timedelta(days=horizon)

    df["qty_target"] = df.groupby(["node_id", "product_id"])["f_ts_lag_1"].transform(
        lambda x: x.shift(-horizon)
    )
    before = len(df)
    df = df.dropna(subset=["qty_target"])
    if before - len(df):
        logger.info("fetch.shifted_target", horizon=horizon, dropped=before - len(df))

    return TrainingData(train=df, inference=inference_df)
