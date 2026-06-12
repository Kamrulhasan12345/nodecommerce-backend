"""Integration tests for the feature_store package."""

import datetime

import pandas as pd
import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")


class TestFeatureStoreImports:
    @pytest.mark.integration
    def test_feature_store_imports(self):
        from feature_store import (
            ColdStartIndex,
            compute_event_features,
            fetch_node_features,
            fetch_product_features,
            fetch_transactions,
            generate_lag_features,
            get_bd_calendar_features,
            recover_ghost_demand,
            run_feature_pipeline,
            save_features,
        )

        assert callable(run_feature_pipeline)
        assert callable(fetch_transactions)
        assert callable(save_features)
        assert callable(recover_ghost_demand)
        assert callable(generate_lag_features)
        assert callable(get_bd_calendar_features)
        assert callable(ColdStartIndex)
        assert callable(compute_event_features)
        assert callable(fetch_node_features)
        assert callable(fetch_product_features)


class TestComputeFeatures:
    @pytest.mark.integration
    async def test_fetch_transactions(self, seed_transactions):
        from feature_store import fetch_transactions

        df = await fetch_transactions()

        assert isinstance(df, pd.DataFrame)
        assert not df.empty
        assert all(c in df.columns for c in ("node_id", "product_id", "date", "qty"))

    @pytest.mark.integration
    async def test_fetch_transactions_empty(self):
        from feature_store import fetch_transactions

        df = await fetch_transactions()

        assert isinstance(df, pd.DataFrame)

    @pytest.mark.integration
    async def test_recover_ghost_demand(self):
        from feature_store import recover_ghost_demand

        df = pd.DataFrame({
            "node_id": ["n1", "n1", "n1", "n1", "n1", "n1", "n1", "n1", "n1", "n1",
                        "n1", "n1", "n1", "n1", "n1", "n1"],
            "product_id": ["p1"] * 16,
            "date": pd.date_range("2025-01-01", periods=16, freq="D").date,
            "qty": [10.0, 12.0, 0.0, 11.0, 13.0, 0.0, 14.0, 15.0, 0.0, 12.0,
                    11.0, 13.0, 14.0, 0.0, 15.0, 16.0],
        })

        result = recover_ghost_demand(df)

        assert "is_ghost" in result.columns
        assert "recovered_qty" in result.columns
        assert result["recovered_qty"].iloc[2] > 0
        assert bool(result["is_ghost"].iloc[2])

    @pytest.mark.integration
    def test_generate_lag_features(self):
        from feature_store import generate_lag_features

        np = pytest.importorskip("numpy")
        df = pd.DataFrame({
            "node_id": ["n1"] * 60,
            "product_id": ["p1"] * 60,
            "date": pd.date_range("2025-01-01", periods=60, freq="D").date,
            "d_corrected": list(range(60)),
        })

        result = generate_lag_features(df)

        for col in ["qty_lag_1d", "qty_lag_2d", "qty_lag_4d", "qty_lag_8d",
                     "qty_lag_12d", "qty_lag_52d", "qty_lag_7d_mean",
                     "qty_lag_14d_mean", "qty_lag_7d_std", "qty_lag_14d_std",
                     "qty_yoy_ratio", "qty_trend_slope", "obs_count"]:
            assert col in result.columns, f"Missing column: {col}"

    @pytest.mark.integration
    def test_get_bd_calendar_features(self):
        from feature_store import get_bd_calendar_features

        import datetime

        features = get_bd_calendar_features(datetime.date(2025, 7, 15))

        assert features["f_cal_month"] == 7
        assert features["f_cal_is_monsoon"] == 1
        assert features["f_cal_is_cyclone_season"] == 1

        features_jan = get_bd_calendar_features(datetime.date(2025, 1, 1))
        assert features_jan["f_cal_is_monsoon"] == 0
        assert features_jan["f_cal_is_cyclone_season"] == 0
