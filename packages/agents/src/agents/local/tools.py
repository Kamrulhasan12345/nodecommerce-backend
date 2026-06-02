"""MCP tool functions for the Local Seller Agent ReAct loop."""

from typing import Any

import structlog
from core.db import get_session
from core.models.layer1_raw import InventoryState
from core.models.layer2_forecasting import DemandForecast
from core.neo4j_client import get_neo4j_driver
from knowledge_graph.skg.query import get_top_products
from sqlalchemy import func, select

logger = structlog.get_logger(__name__)


async def check_inventory(node_id: str, product_id: str | None = None) -> dict[str, Any]:
    """Check current stock for a node, optionally filtered by product."""
    async with get_session() as session:
        query = select(InventoryState).where(InventoryState.node_id == node_id)
        if product_id:
            query = query.where(InventoryState.product_id == product_id)
        result = await session.execute(query)
        items = result.scalars().all()

    if not items:
        return {"node_id": node_id, "stock": [], "message": "No inventory found"}

    return {
        "node_id": node_id,
        "stock": [
            {"product_id": i.product_id, "current_stock": i.current_stock, "last_updated": i.last_updated.isoformat()}
            for i in items
        ],
        "total_items": len(items),
    }


async def query_recsys(node_id: str, k: int = 10) -> dict[str, Any]:
    """Get top-K affinity scores for a node."""
    driver = await get_neo4j_driver()
    products = await get_top_products(driver, node_id, n=k)
    return {
        "node_id": node_id,
        "top_products": products,
        "count": len(products),
    }


async def get_shelf_status(node_id: str) -> dict[str, Any]:
    """Get overall shelf status for a node (stock counts and recent demand)."""
    async with get_session() as session:
        inv_query = select(
            InventoryState.product_id,
            InventoryState.current_stock,
            InventoryState.last_updated,
        ).where(InventoryState.node_id == node_id)
        inv_result = await session.execute(inv_query)
        stock_items = inv_result.all()

        forecast_query = (
            select(DemandForecast.product_id, func.avg(DemandForecast.p90_final).label("avg_demand"))
            .where(DemandForecast.node_id == node_id)
            .group_by(DemandForecast.product_id)
        )
        forecast_result = await session.execute(forecast_query)
        forecast_map = {r.product_id: r.avg_demand for r in forecast_result.all()}

    shelves = []
    for item in stock_items:
        avg_demand = forecast_map.get(item.product_id, 0)
        stockout_risk = 1.0 - (item.current_stock / (avg_demand + item.current_stock + 1))
        shelves.append({
            "product_id": item.product_id,
            "current_stock": item.current_stock,
            "avg_daily_demand": round(avg_demand, 2),
            "stockout_risk": round(min(stockout_risk, 1.0), 3),
        })

    shelves.sort(key=lambda x: x["stockout_risk"], reverse=True)
    return {"node_id": node_id, "shelves": shelves, "count": len(shelves)}


async def get_competitor_price(product_id: str) -> dict[str, Any]:
    """Get average competitor pricing for a product across nodes."""
    async with get_session() as session:
        from core.models.layer1_raw import Product, Transaction
        query = (
            select(func.avg(Transaction.unit_price).label("avg_price"))
            .where(Transaction.product_id == product_id)
        )
        result = await session.execute(query)
        row = result.one_or_none()

        prod = await session.get(Product, product_id)

    return {
        "product_id": product_id,
        "product_name": prod.name if prod else "unknown",
        "avg_market_price": round(row.avg_price, 2) if row and row.avg_price else None,
    }


async def query_macro_coverage(district_id: str, product_id: str, horizon: int = 7) -> dict[str, Any]:
    """Check if this district+product is already covered by macro forecasts or central multipliers."""
    async with get_session() as session:
        from core.models.layer2_forecasting import MacroForecast
        from core.models.layer5_central import CentralMultiplier

        mf_query = select(MacroForecast).where(
            MacroForecast.district_id == district_id,
            MacroForecast.product_id == product_id,
        )
        mf_result = await session.execute(mf_query)
        macro = mf_result.scalars().all()

        cm_query = select(CentralMultiplier).where(
            CentralMultiplier.district_id == district_id,
            CentralMultiplier.product_id == product_id,
            CentralMultiplier.horizon_days >= horizon,
        )
        cm_result = await session.execute(cm_query)
        central = cm_result.scalars().all()

    return {
        "district_id": district_id,
        "product_id": product_id,
        "has_macro_forecast": len(macro) > 0,
        "macro_forecasts": [{"date": str(m.forecast_date), "p90": m.p90_macro} for m in macro[:7]],
        "has_central_multiplier": len(central) > 0,
        "central_multipliers": [{"multiplier": c.multiplier, "confidence": c.confidence_tier} for c in central[:5]],
    }
