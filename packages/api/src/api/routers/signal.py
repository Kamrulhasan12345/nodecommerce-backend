"""Signal ingestion endpoint — accepts seller requests and triggers Local Agent."""

from fastapi import APIRouter, BackgroundTasks, Depends
from monitoring.metrics import agent_run_total
from pydantic import BaseModel, Field

from api.deps import verify_token

router = APIRouter(prefix="/signal", tags=["Signals"])


async def _run_agent_with_metrics(node_id: str, raw_input: str) -> None:
    import time as tmod

    from agents.local.agent import run_local_agent

    start = tmod.time()
    try:
        await run_local_agent(node_id, raw_input)
        agent_run_total.labels(agent_type="local", result="success").inc()
    except Exception:
        agent_run_total.labels(agent_type="local", result="failure").inc()
        raise
    finally:
        from monitoring.metrics import agent_run_duration
        dur = tmod.time() - start
        agent_run_duration.labels(agent_type="local", trigger_type="api").observe(dur)


class SignalRequest(BaseModel):
    node_id: str
    raw_input: str
    source: str = Field(default="text", pattern="^(text|form|voice)$")


class SignalResponse(BaseModel):
    detail: str
    request_id: str | None = None
    status: str


@router.post("", response_model=SignalResponse)
async def ingest_signal(
    payload: SignalRequest,
    background_tasks: BackgroundTasks,
    token: str = Depends(verify_token),
):
    import uuid

    request_id = str(uuid.uuid4())
    agent_run_total.labels(agent_type="local", result="triggered").inc()
    background_tasks.add_task(_run_agent_with_metrics, payload.node_id, payload.raw_input)

    return SignalResponse(
        detail="Signal accepted, Local Agent triggered",
        request_id=request_id,
        status="queued",
    )
