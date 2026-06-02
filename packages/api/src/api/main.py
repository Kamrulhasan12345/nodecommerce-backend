from contextlib import asynccontextmanager

import structlog
import uvicorn
from core.config import settings
from core.db import engine
from core.logger import setup_logging
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api.routers import aco as aco_router
from api.routers import forecasts, internal, inventory
from api.routers import health as health_router
from api.routers import hitl as hitl_router
from api.routers import signal as signal_router

logger = structlog.get_logger()

@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info("Starting up FastAPI application")
    yield
    logger.info("Shutting down FastAPI application")
    await engine.dispose()

app = FastAPI(
    title="Demand Forecasting API",
    description="Bangladesh-wide demand forecasting and supply matchmaking system",
    version="0.1.0",
    lifespan=lifespan
)

# Global exception handler to match CLAUDE.md standard
# {"detail": "...", "code": "ERROR_CODE"}
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception", error=str(exc))
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "code": "INTERNAL_ERROR"},
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": exc.errors(), "code": "VALIDATION_ERROR"},
    )

# Routers
app.include_router(forecasts.router)
app.include_router(inventory.router)
app.include_router(internal.router)
app.include_router(signal_router.router)
app.include_router(hitl_router.router)
app.include_router(aco_router.router)
app.include_router(health_router.router)

def main():
    """Entrypoint for `uv run api` and `make api`"""
    uvicorn.run(
        "api.main:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=True,
    )

if __name__ == "__main__":
    main()
