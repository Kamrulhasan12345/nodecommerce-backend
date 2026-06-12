"""Tests for the Agent Orchestrator."""

from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_handle_local_signal():
    with (
        patch("agents.orchestrator.get_session"),
        patch("agents.local.kg_writeback.get_session"),
        patch("agents.local.kg_writeback.get_neo4j_driver", return_value=AsyncMock()),
    ):
        from agents.orchestrator import handle_local_signal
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



