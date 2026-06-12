"""Integration tests for the monitoring package (requires --integration flag)."""

import pytest
from sqlalchemy import text

pytestmark = pytest.mark.asyncio(loop_scope="function")


class TestMonitoring:
    """Verify monitoring module imports and real-DB health/metric checks."""

    async def test_module_imports(self):
        from monitoring import (
            run_all_health_checks,
            run_all_suites,
            validate_demand_forecasts,
            validate_feature_store,
            validate_recsys_scores,
            run_drift_report,
            detect_feature_drift,
            detect_prediction_drift,
        )
        from monitoring.metrics import (
            pipeline_job_duration,
            pipeline_job_success,
            pipeline_job_failure,
            forecast_count,
            forecast_coverage_pct,
            forecast_mape,
            agent_run_duration,
            agent_run_total,
            agent_tokens_used,
            hitl_queue_depth,
            recsys_affinity_scores,
            inventory_stock_level,
        )

        assert run_all_health_checks is not None
        assert run_all_suites is not None
        assert validate_demand_forecasts is not None
        assert validate_feature_store is not None
        assert validate_recsys_scores is not None
        assert run_drift_report is not None
        assert detect_feature_drift is not None
        assert detect_prediction_drift is not None
        assert pipeline_job_duration is not None
        assert pipeline_job_success is not None
        assert pipeline_job_failure is not None
        assert forecast_count is not None
        assert forecast_coverage_pct is not None
        assert forecast_mape is not None
        assert agent_run_duration is not None
        assert agent_run_total is not None
        assert agent_tokens_used is not None
        assert hitl_queue_depth is not None
        assert recsys_affinity_scores is not None
        assert inventory_stock_level is not None

    async def test_metrics_endpoint(self):
        """Run health checks against real PG — exercises the same queries the
        monitoring package uses for its Prometheus metrics / health endpoint."""
        from monitoring.health_check import run_all_health_checks

        result = await run_all_health_checks()

        assert "overall" in result
        assert result["overall"] in ("PASS", "DEGRADED")
        assert "checked_at" in result
        assert "checks" in result

        for name, check in result["checks"].items():
            assert check["status"] in ("PASS", "WARN", "FAIL")

    async def test_monitoring_db_tables(self):
        """Verify that tables referenced by monitoring queries exist in PG."""
        from core.db import get_session

        expected_tables = {
            "feature_store",
            "demand_forecasts",
            "recsys_scores",
            "pipeline_checkpoints",
            "agent_signals",
            "local_signals",
            "monitoring_imputation_stats",
            "dead_letter_queue",
            "lgb_model",
            "graphrag_cache",
        }

        async with get_session() as session:
            result = await session.execute(
                text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
            )
            existing = {row[0] for row in result.fetchall()}

        missing = expected_tables - existing
        assert not missing, f"Missing tables in PG: {missing}"
