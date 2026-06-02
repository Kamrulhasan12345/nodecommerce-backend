import structlog
from aco.coordinator import ACOCoordinator
from fastapi import APIRouter, Depends, HTTPException, Query
from monitoring.metrics import hitl_queue_depth
from pydantic import BaseModel, ConfigDict
from router.hitl import approve, get_open_escalations, reject

from api.deps import verify_token

logger = structlog.get_logger()
router = APIRouter(prefix="/hitl", tags=["HITL"])


class EscalationItem(BaseModel):
    escalation_id: str
    queue_id: str
    reason_code: str
    approval_status: str
    approved_by: str | None = None
    approved_qty: float | None = None

    model_config = ConfigDict(from_attributes=True)


class ApproveRequest(BaseModel):
    action: str
    approved_by: str
    approved_qty: float | None = None


@router.get("/queue")
async def list_hitl_queue(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    token: str = Depends(verify_token),
):
    escalations = await get_open_escalations(limit=limit, offset=offset)
    hitl_queue_depth.set(len(escalations))
    return {
        "items": [EscalationItem.model_validate(e).model_dump() for e in escalations],
        "total": len(escalations),
    }


@router.post("/{escalation_id}/approve")
async def approve_escalation(
    escalation_id: str,
    body: ApproveRequest,
    token: str = Depends(verify_token),
):
    if body.action not in ("approve", "reject"):
        raise HTTPException(
            status_code=422,
            detail={
                "detail": "action must be 'approve' or 'reject'",
                "code": "VALIDATION_ERROR",
            },
        )

    if body.action == "approve":
        result = await approve(escalation_id, body.approved_by, body.approved_qty)
        if result:
            coordinator = ACOCoordinator()
            try:
                await coordinator.trigger(queue_id=result.queue_id)
            except Exception:
                logger.exception("aco_trigger_failed", escalation_id=escalation_id)
    else:
        result = await reject(escalation_id, body.approved_by)

    if not result:
        raise HTTPException(
            status_code=404,
            detail={
                "detail": f"Escalation {escalation_id} not found",
                "code": "NOT_FOUND",
            },
        )

    return {
        "detail": f"Escalation {escalation_id} {body.action}d",
        "escalation": EscalationItem.model_validate(result).model_dump(),
    }
