"""Internal endpoints — not exposed publicly, no Bearer auth."""


from core.db import get_session
from core.models.layer5_central import CentralSpikeDetection, ForecastRetrigger
from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/internal", tags=["Internal"])


class RetriggerRequest(BaseModel):
    spike_id: str
    event_node_id: str
    z_score: float
    threshold: float
    affected_nodes: list[str]
    affected_products: list[str]


class RetriggerResponse(BaseModel):
    detail: str
    spike_id: str
    retrigger_id: str | None = None


@router.post("/retrigger", response_model=RetriggerResponse)
async def spike_retrigger(payload: RetriggerRequest):
    async with get_session() as session:
        existing_spike = await session.get(CentralSpikeDetection, payload.spike_id)

        if existing_spike is None:
            session.add(CentralSpikeDetection(
                event_node_id=payload.event_node_id,
                z_score=payload.z_score,
                threshold=payload.threshold,
                is_spike=True,
            ))

        import uuid
        retrigger_id = str(uuid.uuid4())
        session.add(ForecastRetrigger(
            spike_id=retrigger_id,
            affected_nodes=payload.affected_nodes,
            affected_products=payload.affected_products,
            processed=False,
        ))

    return RetriggerResponse(
        detail="Retrigger registered",
        spike_id=payload.spike_id,
        retrigger_id=retrigger_id,
    )
