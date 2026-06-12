from core.db import get_session
from core.models.layer2_forecasting import DemandForecast
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from api.deps import verify_token
from api.routers.models import (
    ForecastExplainItem,
    ForecastExplainResponse,
    ForecastItem,
    ForecastResponse,
)

router = APIRouter(prefix="/forecast", tags=["Forecasts"])


@router.get(
    "/{upazila_id}/{product_id}",
    dependencies=[Depends(verify_token)],
)
async def get_forecast(
    upazila_id: str,
    product_id: str,
    horizon: int = Query(7, ge=1, le=28),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    explain: bool = Query(False, description="Return SHAP decomposition"),
):
    async with get_session() as session:
        base_query = select(DemandForecast).where(
            DemandForecast.upazila_id == upazila_id,
            DemandForecast.product_id == product_id,
            DemandForecast.horizon_days <= horizon,
        )

        count_query = select(func.count()).select_from(base_query.subquery())
        total_result = await session.execute(count_query)
        total_found = total_result.scalar() or 0

        data_query = (
            base_query
            .order_by(DemandForecast.period.asc())
            .limit(limit)
            .offset(offset)
        )
        result = await session.execute(data_query)
        forecasts = result.scalars().all()

        if not forecasts:
            raise HTTPException(
                status_code=404,
                detail=f"No forecasts found for upazila {upazila_id} and product {product_id}",
            )

        if explain:
            items = []
            for f in forecasts:
                item = ForecastExplainItem(
                    upazila_id=f.upazila_id,
                    product_id=f.product_id,
                    period=f.period,
                    horizon_days=f.horizon_days,
                    F_P50=f.F_P50,
                    F_P75=f.F_P75,
                    F_P90=f.F_P90,
                    IW=f.IW or 0,
                    agent_participation=f.agent_participation,
                    agent_surge_ratio=f.agent_surge_ratio,
                    agent_days_of_cover=f.agent_days_of_cover,
                    agent_adjustment=f.agent_adjustment,
                    obs_count=f.obs_count or 0,
                    is_cold_start=f.is_cold_start or False,
                    model_version=f.model_version,
                    reconciled=f.reconciled,
                    created_at=f.created_at,
                    decomposition={
                        "baseline": f.delta_baseline,
                        "ts": f.delta_ts,
                        "upazila": f.delta_upazila,
                        "holiday": f.delta_holiday,
                        "event": f.delta_event,
                        "affinity": f.delta_affinity,
                        "calendar": f.delta_calendar,
                    },
                )
                items.append(item)
            return ForecastExplainResponse(
                data=items,
                limit=limit,
                offset=offset,
                total_found=total_found,
            )

        data = [
            ForecastItem(
                upazila_id=f.upazila_id,
                product_id=f.product_id,
                period=f.period,
                horizon_days=f.horizon_days,
                F_P50=f.F_P50,
                F_P75=f.F_P75,
                F_P90=f.F_P90,
                IW=f.IW or 0,
                agent_participation=f.agent_participation,
                agent_surge_ratio=f.agent_surge_ratio,
                agent_days_of_cover=f.agent_days_of_cover,
                agent_adjustment=f.agent_adjustment,
                obs_count=f.obs_count or 0,
                is_cold_start=f.is_cold_start or False,
                model_version=f.model_version,
                reconciled=f.reconciled,
                created_at=f.created_at,
            )
            for f in forecasts
        ]
        return ForecastResponse(
            data=data,
            limit=limit,
            offset=offset,
            total_found=total_found,
        )


@router.get(
    "/health",
    dependencies=[Depends(verify_token)],
)
async def forecast_health():
    async with get_session() as session:
        result = await session.execute(
            select(func.count()).select_from(DemandForecast)
        )
        total = result.scalar() or 0
        return {"total_forecasts": total, "status": "ok"}
