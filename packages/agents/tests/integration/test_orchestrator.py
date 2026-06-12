"""Integration tests for the Agent Orchestrator with real DB.

These tests connect to real PostgreSQL, Neo4j, and Redis via the
_isolated_db fixture (autouse) which provides a NullPool engine.
"""

import pytest
from sqlalchemy import select

pytestmark = pytest.mark.asyncio(loop_scope="function")


@pytest.mark.integration
async def test_handle_local_signal(neo4j_driver):
    """Call handle_local_signal with real PG+Neo4j, verify it inserts a signal."""
    from agents.orchestrator import handle_local_signal
    from core.db import get_session
    from core.models.layer4_agentic import LocalSignal

    result = await handle_local_signal(
        node_id="node-1",
        product_id="RICE-001",
        requested_qty=200.0,
        surplus_qty=50.0,
        current_stock=100.0,
        sales_rate=10.0,
        confidence="high",
    )

    assert result["status"] == "accepted"
    assert result["node_id"] == "node-1"
    assert result["product_id"] == "RICE-001"
    assert result["requested_qty"] == 200.0
    assert result["signal_id"] is not None

    async with get_session() as session:
        row = (
            await session.execute(
                select(LocalSignal).where(LocalSignal.signal_id == result["signal_id"])
            )
        ).scalar_one_or_none()

    assert row is not None
    assert str(row.signal_id) == result["signal_id"]
    assert row.upazila_id == "node-1"
    assert row.product_id == "RICE-001"



