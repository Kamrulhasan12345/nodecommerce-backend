"""Database writer for computed features — v3 typed columns."""
import pandas as pd
import structlog
from core.db import get_session
from core.models.layer2_forecasting import FeatureStore

logger = structlog.get_logger()


def _safe_val(val, default=0.0):
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return default
    return val


async def save_features(df: pd.DataFrame):
    records = df.to_dict(orient="records")
    async with get_session() as session:
        for r in records:
            row = FeatureStore(
                upazila_id=r["node_id"],
                product_id=r["product_id"],
                period=r["date"],
            )

            row.f_ts_lag_1 = _safe_val(r.get("qty_lag_1d"))
            row.f_ts_lag_2 = _safe_val(r.get("qty_lag_2d"))
            row.f_ts_lag_4 = _safe_val(r.get("qty_lag_4d"))
            row.f_ts_lag_8 = _safe_val(r.get("qty_lag_8d"))
            row.f_ts_lag_12 = _safe_val(r.get("qty_lag_12d"))
            row.f_ts_lag_52 = _safe_val(r.get("qty_lag_52d"))
            row.f_ts_roll_mean_4 = _safe_val(r.get("qty_lag_7d_mean"))
            row.f_ts_roll_mean_12 = _safe_val(r.get("qty_lag_14d_mean"))
            row.f_ts_roll_std_4 = _safe_val(r.get("qty_lag_7d_std"))
            row.f_ts_roll_std_12 = _safe_val(r.get("qty_lag_14d_std"))
            row.f_ts_yoy_ratio = _safe_val(r.get("qty_yoy_ratio"))
            row.f_ts_trend_slope = _safe_val(r.get("qty_trend_slope"))
            row.f_ts_obs_count = int(_safe_val(r.get("obs_count"), 0))

            row.f_upz_demand_index = _safe_val(r.get("demand_index"))
            row.f_upz_urban_score = _safe_val(r.get("urban_score"))
            row.f_upz_log_population = _safe_val(r.get("log_population"))
            row.f_upz_log_income = _safe_val(r.get("log_income"))
            row.f_upz_connectivity = _safe_val(r.get("connectivity"))
            row.f_upz_seasonality_ratio = _safe_val(r.get("seasonality_ratio"))
            row.f_upz_cluster_id = int(_safe_val(r.get("cluster_id"), 0))

            row.f_prd_log_price = _safe_val(r.get("log_price"))
            row.f_prd_price_change_pct = _safe_val(r.get("price_change_pct"))
            row.f_prd_is_perishable = int(_safe_val(r.get("is_perishable"), 0))
            row.f_prd_shelf_life_days = int(_safe_val(r.get("shelf_life_days"), 0))

            row.f_cal_week_of_year = int(_safe_val(r.get("week_of_year"), 0))
            row.f_cal_month = int(_safe_val(r.get("month"), 0))
            row.f_cal_quarter = int(_safe_val(r.get("quarter"), 0))
            row.f_cal_is_monsoon = int(_safe_val(r.get("is_monsoon"), 0))
            row.f_cal_is_cyclone_season = int(_safe_val(r.get("is_cyclone_season"), 0))

            row.f_affinity_score = _safe_val(r.get("affinity_score"))

            await session.merge(row)
