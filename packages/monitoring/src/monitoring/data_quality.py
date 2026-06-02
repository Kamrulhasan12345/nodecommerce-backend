from datetime import datetime

import pandas as pd
import structlog

logger = structlog.get_logger(__name__)


def validate_feature_store(df: pd.DataFrame) -> dict[str, int | float | str]:
    issues: list[str] = []
    total = len(df)

    if total == 0:
        return {"status": "FAIL", "total_rows": 0, "issues": ["empty dataframe"]}

    null_node = df["node_id"].isna().sum()
    null_product = df["product_id"].isna().sum()
    null_date = df["date"].isna().sum()
    negative_qty = (df.get("recovered_qty", pd.Series(0)) < 0).sum()
    null_features = df["features"].isna().sum() if "features" in df.columns else 0

    if null_node > 0:
        issues.append(f"{null_node} null node_ids")
    if null_product > 0:
        issues.append(f"{null_product} null product_ids")
    if null_date > 0:
        issues.append(f"{null_date} null dates")
    if negative_qty > 0:
        issues.append(f"{negative_qty} negative recovered_qty")
    if null_features > 0:
        issues.append(f"{null_features} null features")

    status = "PASS" if not issues else "FAIL"
    return {
        "status": status,
        "total_rows": total,
        "unique_nodes": int(df["node_id"].nunique()),
        "unique_products": int(df["product_id"].nunique()),
        "date_min": str(df["date"].min()) if "date" in df.columns else "",
        "date_max": str(df["date"].max()) if "date" in df.columns else "",
        "issues": "; ".join(issues) if issues else "none",
    }


def validate_demand_forecasts(df: pd.DataFrame) -> dict[str, int | float | str]:
    issues: list[str] = []
    total = len(df)

    if total == 0:
        return {"status": "FAIL", "total_rows": 0, "issues": ["empty dataframe"]}

    null_node = df["node_id"].isna().sum()
    null_product = df["product_id"].isna().sum()
    null_date = df["date"].isna().sum()
    negative_p90 = (df.get("p90_final", pd.Series(0)) < 0).sum()
    nan_p90 = df.get("p90_final", pd.Series(0.0)).isna().sum()

    if null_node > 0:
        issues.append(f"{null_node} null node_ids")
    if null_product > 0:
        issues.append(f"{null_product} null product_ids")
    if null_date > 0:
        issues.append(f"{null_date} null dates")
    if negative_p90 > 0:
        issues.append(f"{negative_p90} negative p90_final")
    if nan_p90 > 0:
        issues.append(f"{nan_p90} NaN p90_final")

    status = "PASS" if not issues else "FAIL"
    return {
        "status": status,
        "total_rows": total,
        "unique_nodes": int(df["node_id"].nunique()),
        "unique_products": int(df["product_id"].nunique()),
        "date_min": str(df["date"].min()) if "date" in df.columns else "",
        "date_max": str(df["date"].max()) if "date" in df.columns else "",
        "issues": "; ".join(issues) if issues else "none",
    }


def validate_recsys_scores(df: pd.DataFrame) -> dict[str, int | float | str]:
    issues: list[str] = []
    total = len(df)

    if total == 0:
        return {"status": "FAIL", "total_rows": 0, "issues": ["empty dataframe"]}

    null_node = df["node_id"].isna().sum()
    null_product = df["product_id"].isna().sum()
    s = df.get("affinity_score", pd.Series(0.0))
    out_of_range = ((s < 0) | (s > 1)).sum()
    nan_score = df.get("affinity_score", pd.Series(0.0)).isna().sum()

    if null_node > 0:
        issues.append(f"{null_node} null node_ids")
    if null_product > 0:
        issues.append(f"{null_product} null product_ids")
    if out_of_range > 0:
        issues.append(f"{out_of_range} affinity_score out of [0,1]")
    if nan_score > 0:
        issues.append(f"{nan_score} NaN affinity_score")

    status = "PASS" if not issues else "FAIL"
    return {
        "status": status,
        "total_rows": total,
        "unique_nodes": int(df["node_id"].nunique()),
        "unique_products": int(df["product_id"].nunique()),
        "score_min": float(df["affinity_score"].min()),
        "score_max": float(df["affinity_score"].max()),
        "score_mean": float(df["affinity_score"].mean()),
        "issues": "; ".join(issues) if issues else "none",
    }


def run_all_suites(
    feature_store_df: pd.DataFrame | None = None,
    demand_forecasts_df: pd.DataFrame | None = None,
    recsys_scores_df: pd.DataFrame | None = None,
) -> dict[str, dict]:
    results: dict[str, dict] = {"run_timestamp": datetime.utcnow().isoformat(), "suites": {}}

    if feature_store_df is not None:
        results["suites"]["feature_store"] = validate_feature_store(feature_store_df)

    if demand_forecasts_df is not None:
        results["suites"]["demand_forecasts"] = validate_demand_forecasts(demand_forecasts_df)

    if recsys_scores_df is not None:
        results["suites"]["recsys_scores"] = validate_recsys_scores(recsys_scores_df)

    all_pass = all(s["status"] == "PASS" for s in results["suites"].values())
    results["overall"] = "PASS" if all_pass else "FAIL"
    return results
