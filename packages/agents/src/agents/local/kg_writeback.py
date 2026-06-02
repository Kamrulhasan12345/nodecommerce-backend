"""Writeback from Local Seller Agent to Neo4j SKG and Postgres."""

import uuid
from datetime import datetime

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
    proposed_multiplier: float,
    approved_multiplier: float,
    guardrail_status: str,
    rationale: str,
    valid_from: datetime,
    valid_to: datetime,
) -> str:
    """Write a LocalSignal row to Postgres."""
    signal_id = str(uuid.uuid4())
    async with get_session() as session:
        await session.merge(LocalSignal(
            signal_id=signal_id,
            request_id=request_id,
            proposed_multiplier=proposed_multiplier,
            approved_multiplier=approved_multiplier,
            guardrail_status=guardrail_status,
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
    """Write an Intent node to Neo4j SKG."""
    intent_id = str(uuid.uuid4())
    driver = await get_neo4j_driver()
    await upsert_intent(driver, intent_id, node_id, qty, valid_from, valid_to, status, product_id)
    logger.info("SKG intent written", intent_id=intent_id, node_id=node_id)
    return intent_id


async def write_skg_signal(
    node_id: str,
    product_id: str,
    multiplier: float,
    rationale: str,
    approved: bool = True,
) -> str:
    """Write a PastSignal node to Neo4j SKG."""
    signal_id = str(uuid.uuid4())
    driver = await get_neo4j_driver()
    await upsert_past_signal(driver, signal_id, node_id, product_id, multiplier, rationale, approved)
    logger.info("SKG past signal written", signal_id=signal_id, node_id=node_id)
    return signal_id
