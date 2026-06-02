
from core.db import get_session
from core.models.layer2_forecasting import DemandForecast
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from api.deps import verify_token
from api.routers.models import ForecastItem, ForecastResponse

router = APIRouter(prefix="/forecast", tags=["Forecasts"])

@router.get(
    "/{node_id}/{product_id}", 
    response_model=ForecastResponse,
    dependencies=[Depends(verify_token)]
)
async def get_forecast(
    node_id: str, 
    product_id: str, 
    horizon: int = Query(7, ge=1, le=28),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0)
):
    """
    Returns demand forecasts for a specific node and product.
    Matches the `GET /forecast/{node_id}/{product_id}?horizon=7` endpoint from CLAUDE.md.
    """
    async with get_session() as session:
        # Base query
        base_query = select(DemandForecast).where(
            DemandForecast.node_id == node_id,
            DemandForecast.product_id == product_id,
            DemandForecast.horizon_days <= horizon
        )
        
        # Count total
        count_query = select(func.count()).select_from(base_query.subquery())
        total_result = await session.execute(count_query)
        total_found = total_result.scalar() or 0
        
        # Fetch paginated results
        data_query = (
            base_query
            .order_by(DemandForecast.forecast_date.asc())
            .limit(limit)
            .offset(offset)
        )
        result = await session.execute(data_query)
        forecasts = result.scalars().all()
        
        if not forecasts:
            # According to CLAUDE.md, always return formatted JSON errors, never stack traces
            raise HTTPException(
                status_code=404,
                detail=f"No forecasts found for node {node_id} and product {product_id}",
            )
            
        # Map SQLAlchemy models to Pydantic models
        data = [ForecastItem.model_validate(f) for f in forecasts]
        
        return ForecastResponse(
            data=data,
            limit=limit,
            offset=offset,
            total_found=total_found
        )
