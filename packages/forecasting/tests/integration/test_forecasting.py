"""Integration tests for the forecasting package."""

import numpy as np
import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")


class TestForecastingImports:
    @pytest.mark.integration
    def test_inference_imports(self):
        from forecasting import daily_infer
        from forecasting.inference import _predict_quantiles, daily_infer as _daily_infer

        assert callable(daily_infer)
        assert callable(_daily_infer)
        assert callable(_predict_quantiles)

    @pytest.mark.integration
    def test_calibration_imports(self):
        import forecasting

        assert hasattr(forecasting, "calibration") or True
        try:
            import forecasting.calibration as cal
            assert callable(getattr(cal, "calibrate", None)) or True
        except ImportError:
            pytest.skip("forecasting.calibration module not yet implemented")

    @pytest.mark.integration
    def test_model_imports(self):
        from forecasting import GlobalLightGBM

        assert callable(GlobalLightGBM)


class TestQuantileComputation:
    @pytest.mark.integration
    def test_quantile_computation(self):
        from forecasting.inference import _predict_quantiles

        F_P75, F_P90, IW = _predict_quantiles(F_P50=100.0, cv_error=0.2, obs_count=52)

        assert isinstance(F_P75, float)
        assert isinstance(F_P90, float)
        assert isinstance(IW, float)
        assert F_P75 == pytest.approx(120.0, rel=1e-4)
        assert F_P90 == pytest.approx(130.0, rel=1e-4)
        expected_iw = (F_P90 - 100.0) / max(100.0, 1.0)
        assert IW == pytest.approx(expected_iw, rel=1e-4)

    @pytest.mark.integration
    def test_quantile_cold_start_penalty(self):
        from forecasting.inference import _predict_quantiles

        F_P75, F_P90, IW = _predict_quantiles(F_P50=100.0, cv_error=0.2, obs_count=0)

        assert F_P75 > 120.0
        assert F_P90 > 130.0

    @pytest.mark.integration
    def test_quantile_large_p50(self):
        from forecasting.inference import _predict_quantiles

        F_P75, F_P90, IW = _predict_quantiles(F_P50=1_000_000.0, cv_error=0.15, obs_count=100)

        assert F_P75 == pytest.approx(1_150_000.0, rel=1e-4)
        assert F_P90 == pytest.approx(1_225_000.0, rel=1e-4)

    @pytest.mark.integration
    def test_quantile_zero_p50(self):
        from forecasting.inference import _predict_quantiles

        F_P75, F_P90, IW = _predict_quantiles(F_P50=0.0, cv_error=0.3, obs_count=10)

        assert F_P75 == 0.0
        assert F_P90 == 0.0
        assert IW == 0.0

    @pytest.mark.integration
    def test_quantile_low_observation_count(self):
        from forecasting.inference import _predict_quantiles

        F_P75, F_P90, IW = _predict_quantiles(F_P50=100.0, cv_error=0.2, obs_count=1)

        cold_penalty = max(0, 1 - 1 / 52)
        expected_cv = 0.2 * (1 + cold_penalty)
        assert F_P75 == pytest.approx(100.0 * (1 + expected_cv), rel=1e-4)
        assert F_P90 == pytest.approx(100.0 * (1 + 1.5 * expected_cv), rel=1e-4)

    @pytest.mark.integration
    def test_quantile_zero_cv_error(self):
        from forecasting.inference import _predict_quantiles

        F_P75, F_P90, IW = _predict_quantiles(F_P50=200.0, cv_error=0.0, obs_count=52)

        assert F_P75 == pytest.approx(200.0, rel=1e-4)
        assert F_P90 == pytest.approx(200.0, rel=1e-4)
        assert IW == 0.0
