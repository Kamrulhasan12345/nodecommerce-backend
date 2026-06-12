import uuid
from datetime import date, datetime

import structlog
from core.db import get_session
from core.models.layer4_agentic import LocalSignal
from core.neo4j_client import get_neo4j_driver
from knowledge_graph.skg.writer import upsert_intent, upsert_past_signal

logger = structlog.get_logger(__name__)


async def write_local_signal(
    node_id: str,
    product_id: str,
    request_id: str,
    requested_qty: float,
    surplus_qty: float,
    current_stock: float | None,
    sales_rate: float | None,
    confidence: str,
    guardrail_status: str,
    rationale: str,
) -> str:
    signal_id = str(uuid.uuid4())
    features = {
        "requested_qty": requested_qty,
        "surplus_qty": surplus_qty,
        "current_stock": current_stock,
        "sales_rate": sales_rate,
        "confidence": confidence,
        "rationale": rationale,
    }
    async with get_session() as session:
        await session.merge(LocalSignal(
            signal_id=signal_id,
            request_id=request_id,
            upazila_id=node_id,
            product_id=product_id,
            guardrail_status=guardrail_status,
            features=features,
            n_resellers=1,
            aggregation_date=datetime.utcnow(),
            period=date.today().isoformat(),
        ))
    logger.info("Local signal written", signal_id=signal_id, node_id=node_id, status=guardrail_status)
    return signal_id


async def write_skg_intent(
    node_id: str,
    product_id: str,
    qty: float,
    valid_from: datetime,
    valid_to: datetime,
    status: str = "active",
) -> str:
    intent_id = str(uuid.uuid4())
    driver = await get_neo4j_driver()
    await upsert_intent(driver, intent_id, node_id, qty, valid_from, valid_to, status, product_id)
    logger.info("SKG intent written", intent_id=intent_id, node_id=node_id)
    return intent_id


async def write_skg_signal(
    node_id: str,
    product_id: str,
    requested_qty: float,
    surplus_qty: float,
    rationale: str,
    approved: bool = True,
) -> str:
    signal_id = str(uuid.uuid4())
    driver = await get_neo4j_driver()
    await upsert_past_signal(driver, signal_id, node_id, product_id, requested_qty, rationale, approved)
    logger.info("SKG past signal written", signal_id=signal_id, node_id=node_id)
    return signal_id
