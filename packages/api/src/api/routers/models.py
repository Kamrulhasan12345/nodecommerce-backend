from datetime import date

from pydantic import BaseModel, ConfigDict, Field


# Base response model format defined in CLAUDE.md
class ErrorResponse(BaseModel):
    detail: str
    code: str

class ForecastRequest(BaseModel):
    horizon: int = Field(default=7, ge=1, le=28)
    
class ForecastItem(BaseModel):
    node_id: str
    product_id: str
    forecast_date: date
    p90_final: float
    reconciled: bool

    model_config = ConfigDict(from_attributes=True)

class ForecastResponse(BaseModel):
    data: list[ForecastItem]
    limit: int
    offset: int
    total_found: int
