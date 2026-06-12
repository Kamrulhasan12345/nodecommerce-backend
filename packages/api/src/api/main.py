from contextlib import asynccontextmanager
from pathlib import Path

import structlog
import uvicorn
from core.config import settings
from core.db import engine
from core.logger import setup_logging
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from api.routers import aco as aco_router
from api.routers import dashboard as dashboard_router
from api.routers import dashboard_v3 as dashboard_v3_router
from api.routers import forecasts, internal, inventory
from api.routers import health as health_router
from api.routers import hitl as hitl_router
from api.routers import signal as signal_router

logger = structlog.get_logger()

static_dir = Path(__file__).resolve().parent / "static"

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

# Static files — dashboard frontend
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def investor_dashboard():
        path = static_dir / "investor.html"
        if path.exists():
            return HTMLResponse(content=path.read_text())
        return HTMLResponse("<h1>Dashboard not found</h1>", status_code=404)

    @app.get("/internal", response_class=HTMLResponse, include_in_schema=False)
    async def internal_dashboard():
        path = static_dir / "index.html"
        if path.exists():
            return HTMLResponse(content=path.read_text())
        return HTMLResponse("<h1>Internal dashboard not found</h1>", status_code=404)

# Routers
app.include_router(forecasts.router)
app.include_router(inventory.router)
app.include_router(internal.router)
app.include_router(signal_router.router)
app.include_router(hitl_router.router)
app.include_router(aco_router.router)
app.include_router(health_router.router)
app.include_router(dashboard_router.router)
app.include_router(dashboard_v3_router.router)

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
