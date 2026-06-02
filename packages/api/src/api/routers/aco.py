import time as tmod

import structlog
from aco.coordinator import ACOCoordinator
from core.db import get_session
from core.models import AcoPath, AcoRun
from fastapi import APIRouter, Body, Depends, HTTPException
from monitoring.metrics import aco_run_duration, aco_run_total
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from api.deps import verify_token

logger = structlog.get_logger()
router = APIRouter(prefix="/aco", tags=["ACO"])


class AcoTriggerRequest(BaseModel):
    queue_id: str | None = None


class AcoRunResponse(BaseModel):
    run_id: str
    trigger_type: str
    params: dict
    paths: list[dict] = []
    nodes_ordered: list[str] = []

    model_config = ConfigDict(from_attributes=True)


class AcoPathResponse(BaseModel):
    path_id: str
    run_id: str
    nodes_ordered: list[str]
    total_cost: float
    rank: int

    model_config = ConfigDict(from_attributes=True)


@router.post("/trigger")
async def trigger_aco(
    body: AcoTriggerRequest = Body(default=None),
    token: str = Depends(verify_token),
):
    coordinator = ACOCoordinator()
    if body and body.queue_id:
        from router.queue import get_queue_item
        item = await get_queue_item(body.queue_id)
        if not item:
            raise HTTPException(
                status_code=404,
                detail={
                    "detail": f"Queue item {body.queue_id} not found",
                    "code": "NOT_FOUND",
                },
            )
        queue_id = body.queue_id
    else:
        queue_id = None

    start = tmod.time()
    try:
        run_id = await coordinator.trigger(queue_id=queue_id)
        aco_run_total.labels(run_type="trigger", result="success").inc()
    except Exception:
        aco_run_total.labels(run_type="trigger", result="failure").inc()
        raise
    finally:
        aco_run_duration.labels(run_type="trigger").observe(tmod.time() - start)

    return {"run_id": run_id, "detail": "ACO triggered successfully"}


@router.get("/run/{run_id}")
async def get_aco_run(
    run_id: str,
    token: str = Depends(verify_token),
):
    async with get_session() as session:
        run_result = await session.execute(
            select(AcoRun).where(AcoRun.run_id == run_id)
        )
        run = run_result.scalar_one_or_none()
        if not run:
            raise HTTPException(
                status_code=404,
                detail={
                    "detail": f"ACO run {run_id} not found",
                    "code": "NOT_FOUND",
                },
            )

        paths_result = await session.execute(
            select(AcoPath).where(AcoPath.run_id == run_id).order_by(AcoPath.rank)
        )
        paths = list(paths_result.scalars().all())

        return {
            "run_id": run.run_id,
            "trigger_type": run.trigger_type,
            "params": run.params,
            "paths": [
                {
                    "path_id": p.path_id,
                    "nodes_ordered": p.nodes_ordered,
                    "total_cost": p.total_cost,
                    "rank": p.rank,
                }
                for p in paths
            ],
        }
