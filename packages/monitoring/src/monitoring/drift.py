from datetime import datetime

import pandas as pd
import structlog

logger = structlog.get_logger(__name__)


def detect_feature_drift(
    reference_df: pd.DataFrame,
    current_df: pd.DataFrame,
    numerical_columns: list[str] | None = None,
    threshold: float = 0.05,
) -> list[dict]:
    if numerical_columns is None:
        numerical_columns = reference_df.select_dtypes(include="number").columns.tolist()

    results: list[dict] = []
    for col in numerical_columns:
        if col not in reference_df.columns or col not in current_df.columns:
            continue

        ref = reference_df[col].dropna()
        cur = current_df[col].dropna()

        if len(ref) < 10 or len(cur) < 10:
            continue

        from scipy.stats import ks_2samp
        stat, pvalue = ks_2samp(ref, cur)

        drifted = pvalue < threshold
        ref_mean = float(ref.mean())
        cur_mean = float(cur.mean())
        rel_change = (cur_mean - ref_mean) / (ref_mean + 1e-8)

        results.append({
            "feature": col,
            "ks_statistic": float(stat),
            "p_value": float(pvalue),
            "drifted": bool(drifted),
            "reference_mean": ref_mean,
            "current_mean": cur_mean,
            "relative_change": float(rel_change),
        })

    return results


def detect_prediction_drift(
    reference_scores: pd.Series,
    current_scores: pd.Series,
    threshold: float = 0.05,
) -> dict:
    ref = reference_scores.dropna()
    cur = current_scores.dropna()

    if len(ref) < 10 or len(cur) < 10:
        return {"drifted": False, "reason": "insufficient data"}

    from scipy.stats import ks_2samp
    stat, pvalue = ks_2samp(ref, cur)

    ref_mean = float(ref.mean())
    cur_mean = float(cur.mean())
    ref_std = float(ref.std())
    cur_std = float(cur.std())

    return {
        "drifted": bool(pvalue < threshold),
        "ks_statistic": float(stat),
        "p_value": float(pvalue),
        "reference_mean": ref_mean,
        "current_mean": cur_mean,
        "reference_std": ref_std,
        "current_std": cur_std,
        "reference_count": len(ref),
        "current_count": len(cur),
    }


def run_drift_report(
    reference_data: dict[str, pd.DataFrame | pd.Series],
    current_data: dict[str, pd.DataFrame | pd.Series],
) -> dict:
    results: dict = {
        "run_timestamp": datetime.utcnow().isoformat(),
        "feature_drift": [],
        "prediction_drift": {},
    }

    for key in reference_data:
        ref_item = reference_data[key]
        cur_item = current_data.get(key)

        if cur_item is None:
            continue

        if isinstance(ref_item, pd.DataFrame) and isinstance(cur_item, pd.DataFrame):
            drift_results = detect_feature_drift(ref_item, cur_item)
            results["feature_drift"].extend(
                {"dataset": key, **r} for r in drift_results
            )
        elif isinstance(ref_item, pd.Series) and isinstance(cur_item, pd.Series):
            results["prediction_drift"][key] = detect_prediction_drift(ref_item, cur_item)

    return results
