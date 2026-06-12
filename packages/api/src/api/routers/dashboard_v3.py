"""v3 Dashboard endpoints — upazila-level map data, seller inventory, product list."""

from datetime import date
from typing import Any

import structlog
from core.db import get_session
from core.models.layer1_raw import InventoryState, Node, Product
from core.models.layer2_forecasting import DemandForecast
from fastapi import APIRouter, Query
from sqlalchemy import func, select, text

logger = structlog.get_logger()
router = APIRouter(prefix="/api/v1/dashboard", tags=["Dashboard v3"])


@router.get("/products")
async def get_products() -> dict[str, list[dict[str, Any]]]:
    """Return all products for the filter dropdown."""
    async with get_session() as session:
        rows = await session.execute(
            select(Product.product_id, Product.name, Product.category)
            .order_by(Product.name)
        )
        products = [
            {"product_id": r.product_id, "name": r.name, "category": r.category or ""}
            for r in rows.all()
        ]
    return {"products": products}


@router.get("/business-metrics")
async def get_business_metrics() -> dict[str, Any]:
    """Aggregate business value: total deficit units × base price across all products/upazilas."""
    async with get_session() as session:
        row = await session.execute(
            text("""
                SELECT
                    COALESCE(SUM(GREATEST(0, df."F_P50" - inv.current_stock) * p.base_price), 0)
                        AS total_value_at_risk,
                    COALESCE(SUM(GREATEST(0, df."F_P50" - inv.current_stock)), 0)
                        AS total_deficit_units,
                    COUNT(*) FILTER (WHERE df."F_P50" > COALESCE(inv.current_stock, 0))
                        AS at_risk_pairs
                FROM (
                    SELECT upazila_id, product_id, "F_P50",
                        ROW_NUMBER() OVER (
                            PARTITION BY upazila_id, product_id ORDER BY period DESC
                        ) AS rn
                    FROM demand_forecasts
                ) df
                JOIN products p ON df.product_id = p.product_id
                LEFT JOIN (
                    SELECT n.upazila_id, i.product_id,
                           SUM(i.current_stock) AS current_stock
                    FROM inventory_state i
                    JOIN nodes n ON i.node_id = n.node_id
                    GROUP BY n.upazila_id, i.product_id
                ) inv ON df.upazila_id = inv.upazila_id
                      AND df.product_id = inv.product_id
                WHERE df.rn = 1
            """)
        )
        r = row.one()
        var = round(float(r[0]), 2)
        deficit_units = round(float(r[1]), 0)
        at_risk = r[2] or 0
    return {
        "total_value_at_risk_bdt": var,
        "total_deficit_units": deficit_units,
        "at_risk_pairs": at_risk,
        "label_bdt": f"৳{_fmt_bdt(var)} in stockout risk",
        "label_short": f"৳{_fmt_bdt(var)} at risk",
    }


def _fmt_bdt(val: float) -> str:
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"{val / 1_000:.0f}K"
    return f"{val:.0f}"


@router.get("/map")
async def get_map_data(
    product_id: str = Query(default="rice", description="Product to show"),
    horizon: int = Query(default=7, ge=1, le=28),
) -> list[dict[str, Any]]:
    """Return upazila-level surplus/deficit for choropleth coloring.

    Each row = one upazila with its latest forecast + aggregated inventory.
    """
    async with get_session() as session:
        rows = await session.execute(
            text("""
                SELECT
                    n.upazila_id,
                    n.name,
                    n.district,
                    n.district_id,
                    df."F_P50",
                    df."F_P75",
                    df."IW",
                    df.agent_adjustment,
                    df.active_events,
                    df.is_cold_start,
                    df.model_version,
                    df.period AS forecast_period,
                    COALESCE(inv.current_stock, 0) AS current_stock,
                    COALESCE(inv.products_count, 0) AS products_in_stock
                FROM nodes n
                LEFT JOIN (
                    SELECT upazila_id, "F_P50", "F_P75", "IW", agent_adjustment,
                           active_events, is_cold_start, model_version, period,
                           ROW_NUMBER() OVER (
                               PARTITION BY upazila_id ORDER BY period DESC
                           ) AS rn
                    FROM demand_forecasts
                    WHERE product_id = :pid
                      AND horizon_days <= :horizon
                ) df ON n.upazila_id = df.upazila_id AND df.rn = 1
                LEFT JOIN (
                    SELECT
                        n2.upazila_id,
                        SUM(inv2.current_stock) AS current_stock,
                        COUNT(DISTINCT inv2.product_id) AS products_count
                    FROM inventory_state inv2
                    JOIN nodes n2 ON inv2.node_id = n2.node_id
                    WHERE inv2.product_id = :pid
                    GROUP BY n2.upazila_id
                ) inv ON n.upazila_id = inv.upazila_id
                WHERE n.upazila_id IS NOT NULL
                  AND n.is_active = true
                ORDER BY n.district, n.name
            """),
            {"pid": product_id, "horizon": horizon},
        )
        results = []
        for r in rows.mappings().all():
            stock = r.current_stock or 0.0
            f50 = r.F_P50 or 0.0
            surplus = round(stock - f50, 2)
            results.append({
                "upazila_id": r.upazila_id,
                "name": r.name,
                "district": r.district,
                "district_id": r.district_id,
                "F_P50": f50,
                "F_P75": r.F_P75 or 0.0,
                "IW": r.IW or 0.0,
                "current_stock": stock,
                "surplus_deficit": surplus,
                "agent_adjustment": r.agent_adjustment or 0.0,
                "active_events": r.active_events or [],
                "is_cold_start": r.is_cold_start or False,
                "model_version": r.model_version or "",
                "forecast_period": str(r.forecast_period) if r.forecast_period else "",
                "products_in_stock": r.products_in_stock or 0,
            })
    return results


@router.get("/upazila/{upazila_id}/inventory")
async def get_upazila_inventory(
    upazila_id: str,
    product_id: str = Query(default=None, description="Filter by product"),
) -> dict[str, Any]:
    """Return per-product seller inventory + latest forecast for one upazila."""
    async with get_session() as session:
        node_row = await session.execute(
            select(Node.name, Node.district)
            .where(Node.upazila_id == upazila_id)
            .limit(1)
        )
        node_info = node_row.one_or_none()
        if not node_info:
            return {"upazila_id": upazila_id, "name": "", "district": "", "inventory": [], "summary": {}}

        node_ids = await session.execute(
            select(Node.node_id).where(Node.upazila_id == upazila_id, Node.is_active == True)
        )
        node_id_list = [r[0] for r in node_ids.all()]

    if not node_id_list:
        return {
            "upazila_id": upazila_id,
            "name": node_info.name,
            "district": node_info.district,
            "inventory": [],
            "summary": {"total_products": 0, "total_stock": 0.0, "products_at_risk": 0},
        }

    async with get_session() as session:
        inv_query = select(
            InventoryState.product_id,
            Product.name.label("product_name"),
            InventoryState.current_stock,
            InventoryState.sales_rate,
            InventoryState.stockout_flag,
            InventoryState.last_updated,
        ).join(Product, InventoryState.product_id == Product.product_id
        ).where(InventoryState.node_id.in_(node_id_list))

        if product_id:
            inv_query = inv_query.where(InventoryState.product_id == product_id)

        inv_rows = await session.execute(inv_query.order_by(InventoryState.current_stock.desc()))

        inventory_items = []
        total_stock = 0.0
        total_f50 = 0.0
        products_at_risk = 0

        for r in inv_rows.all():
            stock = float(r.current_stock or 0.0)
            sales_rate = float(r.sales_rate or 0.0)

            forecast_row = await session.execute(
                select(DemandForecast.F_P50, DemandForecast.F_P75)
                .where(
                    DemandForecast.upazila_id == upazila_id,
                    DemandForecast.product_id == r.product_id,
                )
                .order_by(DemandForecast.period.desc())
                .limit(1)
            )
            f = forecast_row.one_or_none()
            f50 = float(f.F_P50) if f else 0.0
            f75 = float(f.F_P75) if f else 0.0

            stockout_days = round(stock / max(sales_rate, 0.01), 1) if sales_rate > 0 else None
            is_shortage = f50 > stock
            if is_shortage:
                products_at_risk += 1

            inventory_items.append({
                "product_id": r.product_id,
                "product_name": r.product_name or r.product_id,
                "current_stock": stock,
                "sales_rate": sales_rate,
                "F_P50": f50,
                "F_P75": f75,
                "stockout_days": stockout_days,
                "stockout_risk": "high" if is_shortage else "low",
                "last_updated": str(r.last_updated) if r.last_updated else "",
            })
            total_stock += stock
            total_f50 += f50

    surplus_deficit = round(total_stock - total_f50, 2)
    return {
        "upazila_id": upazila_id,
        "name": node_info.name,
        "district": node_info.district,
        "inventory": inventory_items,
        "summary": {
            "total_products": len(inventory_items),
            "total_stock": total_stock,
            "total_F_P50": total_f50,
            "overall_surplus_deficit": surplus_deficit,
            "products_at_risk": products_at_risk,
        },
    }


@router.get("/upazila/{upazila_id}/explain")
async def get_upazila_explain(
    upazila_id: str,
    product_id: str = Query(default="rice"),
) -> dict[str, Any]:
    """Return forecast decomposition (SHAP components) for one upazila × product."""
    async with get_session() as session:
        row = await session.execute(
            select(DemandForecast)
            .where(
                DemandForecast.upazila_id == upazila_id,
                DemandForecast.product_id == product_id,
            )
            .order_by(DemandForecast.period.desc())
            .limit(1)
        )
        f = row.scalar_one_or_none()
        if not f:
            return {"upazila_id": upazila_id, "product_id": product_id, "components": {}}

        raw = {
            "baseline": f.delta_baseline or 0,
            "ts": f.delta_ts or 0,
            "upazila": f.delta_upazila or 0,
            "holiday": f.delta_holiday or 0,
            "event": f.delta_event or 0,
            "affinity": f.delta_affinity or 0,
            "calendar": f.delta_calendar or 0,
            "agent_adjustment": f.agent_adjustment or 0,
        }
        total = sum(raw.values())
        components = {
            k: {"value": round(v, 1), "pct": round(v / total * 100, 1) if total != 0 else 0}
            for k, v in raw.items()
        }

    return {
        "upazila_id": upazila_id,
        "product_id": product_id,
        "F_P50": f.F_P50 or 0,
        "IW": f.IW or 0,
        "period": str(f.period),
        "components": components,
    }
