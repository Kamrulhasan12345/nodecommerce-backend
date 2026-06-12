"""Integration tests for the Local Seller Agent ReAct loop.

These tests use mocked LLM responses and do NOT require a live database or Neo4j.
They verify the LangGraph state machine behaves correctly.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_local_agent_builds_and_runs():
    """Test that the Local Agent state graph can be built and invoked with a mock LLM."""
    mock_session = AsyncMock()
    mock_result = AsyncMock()
    mock_result.__aiter__.return_value = iter([])
    mock_result.single = AsyncMock(return_value=None)
    mock_session.run.return_value = mock_result
    mock_driver = MagicMock()
    mock_driver.session.return_value.__aenter__ = AsyncMock(return_value=mock_session)
    mock_driver.session.return_value.__aexit__ = AsyncMock()
    neo4j_patch = patch("agents.local.agent.get_neo4j_driver", return_value=mock_driver)

    with (
        patch("agents.local.agent.ChatGroq") as mock_llm,
        neo4j_patch,
        patch("agents.local.agent.get_session"),
        patch("agents.local.guardrails.get_neo4j_driver", return_value=mock_driver),
        patch("agents.local.guardrails.get_session"),
        patch("agents.local.kg_writeback.get_session"),
        patch("agents.local.kg_writeback.get_neo4j_driver", return_value=mock_driver),
        patch("agents.local.kg_writeback.write_local_signal") as mock_write_signal,
        patch("agents.local.kg_writeback.write_skg_signal"),
        patch("agents.local.kg_writeback.write_skg_intent"),
        patch("agents.local.guardrails.log_guardrail_results"),
        patch("langchain_groq.chat_models.ChatGroq") as mock_guardrail_llm,
        patch("monitoring.metrics.agent_run_total"),
        patch("monitoring.metrics.agent_run_duration"),
        patch("monitoring.metrics.agent_tokens_used"),
    ):
        mock_response = MagicMock()
        mock_response.content = "REQUESTED_QTY: 100.0\nSURPLUS_QTY: 20.0\nCURRENT_STOCK: 50.0\nSALES_RATE: 10.0\nCONFIDENCE: high\nRATIONALE: Festival season restocking"

        mock_instance = AsyncMock()
        mock_instance.ainvoke.return_value = mock_response
        mock_llm.return_value = mock_instance
        mock_guardrail_llm.return_value = mock_instance
        mock_write_signal.return_value = "test-signal-id"

        from agents.local.agent import run_local_agent
        result = await run_local_agent(
            node_id="test-node-001",
            raw_input="need 100 units of RICE-001 for Eid",
        )

    assert result is not None
    assert result.get("node_id") == "test-node-001"
    assert result.get("request_id") is not None


@pytest.mark.asyncio
async def test_local_agent_parses_input():
    """Verify the ingestion step of the local agent produces a ParsedRequest."""
    from agents.local.ingestion import parse_seller_request

    parsed = parse_seller_request("node-1", "need 50 kg of FISH-002 from 2026-06-10")
    assert parsed.node_id == "node-1"
    assert parsed.parsed_qty == 50.0
    assert parsed.parsed_sku is not None
    assert parsed.valid_from is not None


@pytest.mark.asyncio
async def test_local_agent_handles_empty_input():
    from agents.local.agent import _default_state

    state = _default_state("node-1", "")
    assert state["node_id"] == "node-1"
    assert state["raw_input"] == ""
    assert state["iteration"] == 0
    assert state["max_iterations"] == 10
