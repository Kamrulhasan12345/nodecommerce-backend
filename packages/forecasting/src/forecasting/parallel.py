"""Parallel dispatch for local LightGBM training."""
import pandas as pd
import structlog
from joblib import Parallel, delayed

from forecasting.local import LocalForecaster

logger = structlog.get_logger()


def train_and_predict_local(
    node_id: str,
    train_data: pd.DataFrame,
    infer_data: pd.DataFrame,
) -> pd.DataFrame:
    forecaster = LocalForecaster(node_id)
    forecaster.train(train_data)
    infer_row = infer_data[infer_data["node_id"] == node_id].copy()
    if infer_row.empty:
        infer_row = train_data.sort_values("date").tail(1).copy()
    preds = forecaster.predict(infer_row)
    infer_row["p90_local"] = preds
    return infer_row[["node_id", "product_id", "date", "p90_local"]]


def run_local_forecasts(
    train_df: pd.DataFrame,
    infer_df: pd.DataFrame,
) -> pd.DataFrame:
    node_ids = train_df["node_id"].unique()
    local_results = Parallel(n_jobs=-1)(
        delayed(train_and_predict_local)(nid, train_df[train_df["node_id"] == nid], infer_df)
        for nid in node_ids
    )
    return pd.concat(local_results, ignore_index=True)
