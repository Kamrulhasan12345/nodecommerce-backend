"""Spam interaction filter for RecSys input data."""
import pandas as pd
import structlog

logger = structlog.get_logger()

ZSCORE_THRESHOLD = 3.0


def filter_spam_interactions(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty or "recovered_qty" not in df.columns:
        return df
    mean = df["recovered_qty"].mean()
    std = df["recovered_qty"].std()
    if std == 0:
        return df
    df = df.copy()
    df["z_score"] = (df["recovered_qty"] - mean) / std
    mask = df["z_score"].abs() <= ZSCORE_THRESHOLD
    removed = (~mask).sum()
    if removed:
        logger.info("spam_interactions_removed", count=removed)
    return df[mask].drop(columns=["z_score"])
