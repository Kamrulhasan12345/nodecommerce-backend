"""Signal ingestion endpoints — v3 typed features and legacy agent-trigger."""

import uuid
from datetime import UTC, date, datetime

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
    request_id = str(uuid.uuid4())
    agent_run_total.labels(agent_type="local", result="triggered").inc()
    background_tasks.add_task(_run_agent_with_metrics, payload.node_id, payload.raw_input)

    return SignalResponse(
        detail="Signal accepted, Local Agent triggered",
        request_id=request_id,
        status="queued",
    )


class AgentSignalRequest(BaseModel):
    upazila_id: str
    product_id: str
    requested_qty: float = Field(ge=0)
    surplus_qty: float = Field(default=0, ge=0)
    current_stock: float | None = None
    sales_rate: float | None = None
    confidence: str = Field(default="medium", pattern="^(high|medium|low)$")
    guardrail_status: str = Field(default="passed", pattern="^(passed|flagged|blocked)$")


class AgentSignalResponse(BaseModel):
    detail: str
    signal_id: str
    status: str


@router.post("/agent", response_model=AgentSignalResponse)
async def ingest_agent_signal(
    payload: AgentSignalRequest,
    token: str = Depends(verify_token),
):
    from core.db import get_session
    from core.models.layer4_agentic import LocalSignal

    signal_id = str(uuid.uuid4())
    features = {
        "requested_qty": payload.requested_qty,
        "surplus_qty": payload.surplus_qty,
        "current_stock": payload.current_stock,
        "sales_rate": payload.sales_rate,
        "confidence": payload.confidence,
    }
    async with get_session() as session:
        await session.merge(LocalSignal(
            signal_id=signal_id,
            request_id=signal_id,
            upazila_id=payload.upazila_id,
            product_id=payload.product_id,
            guardrail_status=payload.guardrail_status,
            features=features,
            n_resellers=1,
            aggregation_date=datetime.now(UTC),
            period=date.today().isoformat(),
        ))

    agent_run_total.labels(agent_type="local", result="triggered").inc()
    return AgentSignalResponse(
        detail="Agent signal ingested",
        signal_id=signal_id,
        status="accepted",
    )
