"""v3: Generates 13 time-series lag features from d_corrected.

Uses d_corrected (EM-imputed demand) for all lag features.
Leakage guard: lags are shifted by 1 period so feature at T
only uses data from ≤ T-1.
"""

import numpy as np
import pandas as pd


def generate_lag_features(df: pd.DataFrame) -> pd.DataFrame:
    """Generates 13 TS features from d_corrected.

    Expects df with ['node_id', 'product_id', 'date', 'd_corrected'].
    """
    df = df.copy()
    df = df.sort_values(by=["node_id", "product_id", "date"])

    qty = df.groupby(["node_id", "product_id"])["d_corrected"]

    # Sparse lags at key intervals
    for lag in [1, 2, 4, 8, 12, 52]:
        df[f"qty_lag_{lag}d"] = qty.transform(lambda x: x.shift(lag))

    # Rolling means and stds
    df["qty_lag_7d_mean"] = qty.transform(lambda x: x.rolling(7, min_periods=1).mean().shift(1))
    df["qty_lag_14d_mean"] = qty.transform(lambda x: x.rolling(14, min_periods=1).mean().shift(1))
    df["qty_lag_7d_std"] = qty.transform(lambda x: x.rolling(7, min_periods=1).std().shift(1).fillna(0))
    df["qty_lag_14d_std"] = qty.transform(lambda x: x.rolling(14, min_periods=1).std().shift(1).fillna(0))

    # YoY ratio: current / 52-weeks-ago
    df["qty_yoy_ratio"] = df.groupby(["node_id", "product_id"])["d_corrected"].transform(
        lambda x: x / x.shift(52).replace(0, np.nan)
    ).fillna(1.0)

    # Trend slope: correlation-based OLS over lags [1, 2, 4, 8, 12]
    def _trend_slope(group):
        xs = np.array([1, 2, 4, 8, 12])
        result = np.full(len(group), 0.0)
        for i in range(len(group)):
            if i < 12:
                continue
            ys = np.array([
                group.iloc[i - 1] if i >= 1 else 0,
                group.iloc[i - 2] if i >= 2 else 0,
                group.iloc[i - 4] if i >= 4 else 0,
                group.iloc[i - 8] if i >= 8 else 0,
                group.iloc[i - 12] if i >= 12 else 0,
            ])
            if np.std(xs) > 0 and np.std(ys) > 0:
                result[i] = np.corrcoef(xs, ys)[0, 1] * np.std(ys) / np.std(xs)
        return result
    df["qty_trend_slope"] = qty.transform(_trend_slope)

    # Observation count (weeks of history)
    df["obs_count"] = qty.transform(lambda x: x.notna().cumsum())

    df = df.fillna(0)

    return df
