"""v3: Log-normal EM imputation for right-censored demand.

Assumes log(d_true) ∼ N(μ, σ²). During stockouts, observed demand
is min(d_true, stock_level). EM estimates the true demand.

Reference: IMPLEMENTATION_GUIDE.md §5.1
"""

from math import erf, exp, log, sqrt

import numpy as np
import pandas as pd
import structlog

logger = structlog.get_logger()

_MAX_ITER = 50
_TOL = 1e-4


def _detect_stockout_voting(
    df: pd.DataFrame,
    qty_col: str = "qty",
    stock_col: str | None = None,
    inflow_col: str | None = None,
    neighbor_df: pd.DataFrame | None = None,
) -> pd.Series:
    votes = pd.DataFrame(index=df.index)
    votes["vote"] = 0

    if stock_col and stock_col in df.columns:
        nonzero = df.loc[df[stock_col] > 0, stock_col]
        if len(nonzero) >= 5:
            threshold = nonzero.quantile(0.1)
            votes["vote"] += (df[stock_col] <= threshold).astype(int)

    if inflow_col and inflow_col in df.columns:
        votes["vote"] += (df[inflow_col] == 0).astype(int)

    if neighbor_df is not None and qty_col in df.columns:
        merged = df[[qty_col]].merge(
            neighbor_df.groupby("product_id")[qty_col].mean().rename("neighbor_mean"),
            left_on="product_id", right_index=True, how="left",
        )
        zero_sale = (df[qty_col] == 0)
        neighbor_positive = (merged["neighbor_mean"].fillna(0) > 0)
        votes["vote"] += (zero_sale & neighbor_positive).astype(int)

    return votes["vote"] >= 2


def _em_impute_log_normal(
    observed: np.ndarray,
    censored: np.ndarray,
    censoring_point: float,
    max_iter: int = _MAX_ITER,
    tol: float = _TOL,
) -> np.ndarray:
    """EM algorithm for right-censored log-normal demand.

    Args:
        observed: Array of observed demand values
        censored: Boolean array, True where censored (stockout occurred)
        censoring_point: Stock level at time of censoring

    Returns:
        d_corrected: Array with censored observations imputed
    """
    corrected = observed.copy()
    uncensored_logs = np.log(observed[~censored & (observed > 0)])

    if len(uncensored_logs) == 0:
        return corrected

    mu = float(uncensored_logs.mean())
    sigma = max(float(uncensored_logs.std()), 0.1)

    for iteration in range(max_iter):
        mu_old, sigma_old = mu, sigma

        for i in range(len(observed)):
            if not censored[i]:
                continue
            log_c = log(max(censoring_point, 1.0))
            z = (log_c - mu) / sigma

            if z < -10:
                corrected[i] = exp(log_c) * 1.05
            elif z > 10:
                corrected[i] = observed[i]
            else:
                phi_z = exp(-0.5 * z ** 2) / sqrt(2 * np.pi)
                Phi_z = 0.5 * (1 + erf(z / sqrt(2)))
                denom = 1.0 - Phi_z
                if denom < 1e-10:
                    denom = 1e-10
                e_log_y = mu + sigma * phi_z / denom
                corrected[i] = exp(min(e_log_y, 50.0))

        log_vals = np.log(corrected[corrected > 0])
        if len(log_vals) == 0:
            break
        mu = float(log_vals.mean())
        sigma = max(float(log_vals.std()), 0.1)

        if abs(mu - mu_old) < tol and abs(sigma - sigma_old) < tol:
            break

    return corrected


def impute_censored_demand(
    df: pd.DataFrame,
    qty_col: str = "qty",
    product_id_col: str = "product_id",
    stock_col: str | None = None,
    inflow_col: str | None = None,
    neighbor_df: pd.DataFrame | None = None,
    censoring_point: float = 0.0,
) -> pd.DataFrame:
    """Impute censored demand using log-normal EM.

    Returns df with 'd_corrected' column (imputed demand) and
    '_imputed' flag column.
    """
    df = df.copy()
    df["d_corrected"] = df[qty_col].astype(float)
    df["_imputed"] = 0

    censored = _detect_stockout_voting(df, qty_col, stock_col, inflow_col, neighbor_df)
    if not censored.any():
        return df

    for cat in df[product_id_col].unique():
        mask = df[product_id_col] == cat
        sub = df.loc[mask, qty_col].values.astype(np.float64)
        c_mask = censored.loc[mask].values

        if len(sub) < 10 or not c_mask.any():
            continue

        uncensored_obs = sub[~c_mask & (sub > 0)]
        if len(uncensored_obs) < 5:
            continue

        cp = censoring_point if censoring_point > 0 else float(np.percentile(sub[sub > 0], 10)) if (sub > 0).any() else 1.0
        corrected = _em_impute_log_normal(sub, c_mask, cp)

        df.loc[mask & censored, "d_corrected"] = corrected[c_mask]
        df.loc[mask & censored, "_imputed"] = 1

    imputed_count = int(df["_imputed"].sum())
    if imputed_count:
        logger.info("impute.complete", imputed_rows=imputed_count, total_rows=len(df))
    return df
