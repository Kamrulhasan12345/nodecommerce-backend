import numpy as np
import pandas as pd


def recover_ghost_demand(df: pd.DataFrame) -> pd.DataFrame:
    """
    Identifies 'ghost demand' (times when stockouts prevented sales).
    Uses a simple rule-based approach: if qty is 0 but rolling expected > threshold,
    it's likely a stockout, not a demand gap.

    This is more robust and interpretable than IsolationForest on 2 features.
    """
    df = df.copy()
    df = df.sort_values(by=["node_id", "product_id", "date"])

    # Rolling 14-day mean of only non-zero sales days
    df["qty_non_zero"] = df["qty"].replace(0, np.nan)
    df["rolling_expected"] = df.groupby(["node_id", "product_id"])["qty_non_zero"].transform(
        lambda x: x.rolling(14, min_periods=1).mean().shift(1)
    )
    df["rolling_expected"] = df["rolling_expected"].fillna(0)
    df["qty"] = df["qty"].fillna(0)

    # Rule: ghost demand if qty=0 AND rolling_expected > threshold (5% of median or at least 1)
    node_product_median = df.groupby(["node_id", "product_id"])["qty_non_zero"].transform("median")
    threshold = np.maximum(node_product_median * 0.05, 1.0)
    threshold = threshold.fillna(1.0)

    df["is_ghost"] = (df["qty"] == 0) & (df["rolling_expected"] > threshold)

    df["recovered_qty"] = df["qty"]
    df.loc[df["is_ghost"], "recovered_qty"] = df.loc[df["is_ghost"], "rolling_expected"]

    return df
