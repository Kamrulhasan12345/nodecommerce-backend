from fastapi import APIRouter
from prometheus_client import REGISTRY, generate_latest
from starlette.responses import PlainTextResponse

router = APIRouter(tags=["System"])


@router.get("/health")
async def health_check():
    return {"status": "ok", "version": "0.1.0"}


@router.get("/metrics", response_class=PlainTextResponse)
async def metrics():
    return generate_latest(REGISTRY)
