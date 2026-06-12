from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    detail: str
    code: str


class ForecastRequest(BaseModel):
    horizon: int = Field(default=7, ge=1, le=28)


class ForecastItem(BaseModel):
    upazila_id: str
    product_id: str
    period: date
    horizon_days: int
    F_P50: float = 0
    F_P75: float = 0
    F_P90: float = 0
    IW: float = 0
    agent_participation: float | None = None
    agent_surge_ratio: float | None = None
    agent_days_of_cover: float | None = None
    agent_adjustment: float | None = None
    obs_count: int = 0
    is_cold_start: bool = False
    model_version: str | None = None
    reconciled: bool = False
    created_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class ForecastExplainItem(ForecastItem):
    decomposition: dict = Field(default_factory=dict)


class ForecastResponse(BaseModel):
    data: list[ForecastItem]
    limit: int
    offset: int
    total_found: int


class ForecastExplainResponse(BaseModel):
    data: list[ForecastExplainItem]
    limit: int
    offset: int
    total_found: int
