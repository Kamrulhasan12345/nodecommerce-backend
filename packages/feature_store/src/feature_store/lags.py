import pandas as pd


def generate_lag_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Generates rolling lag features for (node_id, product_id) timeseries.
    Expects df with ['node_id', 'product_id', 'date', 'qty'].

    Uses raw qty (not recovered_qty) to avoid recursive leakage:
    - recovered_qty contains imputed values from ghost detection
    - Using imputed values in both X (lags) and y (target) creates circular dependency
    - Raw qty lags represent actual observed history, keeping X and y independent
    """
    df = df.copy()
    df = df.sort_values(by=["node_id", "product_id", "date"])

    windows = [7, 14, 28]

    for w in windows:
        df[f"qty_lag_{w}d_sum"] = df.groupby(["node_id", "product_id"])["qty"].transform(
            lambda x: x.rolling(w, min_periods=1).sum().shift(1)
        )
        df[f"qty_lag_{w}d_mean"] = df.groupby(["node_id", "product_id"])["qty"].transform(
            lambda x: x.rolling(w, min_periods=1).mean().shift(1)
        )

    df = df.fillna(0)

    return df
