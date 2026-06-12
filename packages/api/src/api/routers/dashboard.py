"""Dashboard API endpoints — summary, forecast map, inventory, routes."""

from datetime import UTC, datetime
from typing import Any

import structlog
from core.db import get_session
from core.models.layer1_raw import InventoryState, Node, Product
from core.models.layer2_forecasting import (
    DemandForecast,
    LgbModel,
    PipelineCheckpoint,
)
from fastapi import APIRouter
from sqlalchemy import func, select, text

logger = structlog.get_logger()
router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary")
async def get_dashboard_summary() -> dict[str, Any]:
    async with get_session() as session:
        result = await session.execute(
            select(PipelineCheckpoint).order_by(PipelineCheckpoint.checkpoint_date.desc()).limit(20)
        )
        checkpoints = result.scalars().all()
        seen: dict[str, PipelineCheckpoint] = {}
        for cp in checkpoints:
            if cp.job_name not in seen:
                seen[cp.job_name] = cp
        pipeline_status = []
        for cp in seen.values():
            age = None
            if cp.completed_at:
                age = round((datetime.now(UTC) - cp.completed_at).total_seconds() / 3600, 1)
            pipeline_status.append({
                "job_name": cp.job_name,
                "last_run": str(cp.completed_at) if cp.completed_at else None,
                "status": cp.status,
                "age_hours": age,
            })

        result = await session.execute(
            select(LgbModel).order_by(LgbModel.trained_date.desc()).limit(1)
        )
        model = result.scalar_one_or_none()
        model_info = {
            "trained_date": str(model.trained_date) if model else None,
            "cv_mae": model.cv_mae_mean if model else None,
            "best_iteration": model.best_iteration if model else None,
        }

        result = await session.execute(select(func.count()).select_from(DemandForecast))
        total_forecasts = result.scalar() or 0
        result = await session.execute(select(func.count()).select_from(InventoryState))
        total_inventory = result.scalar() or 0
        result = await session.execute(select(func.count()).select_from(Node))
        node_count = result.scalar() or 0
        result = await session.execute(select(func.count()).select_from(Product))
        product_count = result.scalar() or 0
        result = await session.execute(text("SELECT COUNT(DISTINCT district_id) FROM nodes"))
        district_count = result.scalar() or 0

    return {
        "pipeline_status": pipeline_status,
        "model_info": model_info,
        "total_forecasts": total_forecasts,
        "total_inventory_items": total_inventory,
        "district_count": district_count,
        "product_count": product_count,
        "node_count": node_count,
    }


@router.get("/forecast-map")
async def get_forecast_map() -> list[dict[str, Any]]:
    async with get_session() as session:
        result = await session.execute(
            text("""
                SELECT n.node_id, n.district_id, n.name, n.city,
                       df."F_P50", df."F_P75", df."F_P90",
                       s.avg_stock
                FROM nodes n
                LEFT JOIN (
                    SELECT upazila_id AS node_id, "F_P50", "F_P75", "F_P90",
                           ROW_NUMBER() OVER (
                               PARTITION BY upazila_id ORDER BY period DESC
                           ) AS rn
                    FROM demand_forecasts
                ) df ON n.node_id = df.node_id AND df.rn = 1
                LEFT JOIN (
                    SELECT node_id, AVG(current_stock) AS avg_stock
                    FROM inventory_state
                    GROUP BY node_id
                ) s ON n.node_id = s.node_id
            """)
        )
        rows = result.mappings().all()
        return [dict(r) for r in rows]


@router.get("/forecast-map-aggregated")
async def get_forecast_map_aggregated() -> list[dict[str, Any]]:
    async with get_session() as session:
        result = await session.execute(
            text("""
                SELECT n.district_id,
                       COUNT(DISTINCT n.node_id) AS node_count,
                       AVG(df."F_P50") AS avg_demand,
                       SUM(df."F_P75") AS total_allocation,
                       COALESCE(AVG(s.avg_stock), 0) AS avg_inventory,
                       COALESCE(AVG(s.avg_stock), 0) - AVG(df."F_P50") AS surplus_deficit
                FROM nodes n
                LEFT JOIN (
                    SELECT upazila_id AS node_id, "F_P50", "F_P75",
                           ROW_NUMBER() OVER (
                               PARTITION BY upazila_id ORDER BY period DESC
                           ) AS rn
                    FROM demand_forecasts
                ) df ON n.node_id = df.node_id AND df.rn = 1
                LEFT JOIN (
                    SELECT node_id, AVG(current_stock) AS avg_stock
                    FROM inventory_state
                    GROUP BY node_id
                ) s ON n.node_id = s.node_id
                GROUP BY n.district_id
            """)
        )
        rows = result.mappings().all()
        return [dict(r) for r in rows]


@router.get("/inventory-summary")
async def get_inventory_summary() -> list[dict[str, Any]]:
    async with get_session() as session:
        result = await session.execute(
            text("""
                SELECT n.district_id, n.city, i.node_id, i.product_id,
                       i.current_stock, i.last_updated
                FROM inventory_state i
                JOIN nodes n ON i.node_id = n.node_id
                ORDER BY i.current_stock DESC
                LIMIT 200
            """)
        )
        rows = result.mappings().all()
        return [dict(r) for r in rows]


@router.get("/recent-routes")
async def get_recent_routes() -> list[dict[str, Any]]:
    async with get_session() as session:
        result = await session.execute(
            text("""
                SELECT ap.run_id, ap.nodes_ordered, ap.total_cost, ap.rank,
                       ar.trigger_type, ar.created_at
                FROM aco_paths ap
                JOIN aco_runs ar ON ap.run_id = ar.run_id
                ORDER BY ar.created_at DESC
                LIMIT 10
            """)
        )
        rows = result.mappings().all()
        return [dict(r) for r in rows]


@router.get("/forecast-trend/{district}")
async def get_forecast_trend(district: str) -> list[dict[str, Any]]:
    async with get_session() as session:
        result = await session.execute(
            text("""
                SELECT df.period AS forecast_date, df.upazila_id AS node_id, df.product_id,
                       df."F_P50", df."F_P75", df."F_P90"
                FROM demand_forecasts df
                JOIN nodes n ON df.upazila_id = n.node_id
                WHERE n.district_id = :d
                ORDER BY df.period
                LIMIT 500
            """),
            {"d": district},
        )
        rows = result.mappings().all()
        return [dict(r) for r in rows]
