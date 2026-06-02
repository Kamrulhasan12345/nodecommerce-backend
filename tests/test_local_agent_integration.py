"""Integration tests for the Local Seller Agent ReAct loop.

These tests use mocked LLM responses and do NOT require a live database or Neo4j.
They verify the LangGraph state machine behaves correctly.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


async def _mock_neo4j_driver(*args, **kwargs):
    """Create a mock AsyncDriver that supports async sessions."""
    session = AsyncMock()
    result = AsyncMock()
    result.__aiter__.return_value = iter([])
    result.single = AsyncMock(return_value=None)
    session.run.return_value = result
    driver = MagicMock()
    driver.session.return_value = session  # async with session works b/c AsyncMock has __aenter__
    return driver


@pytest.mark.asyncio
async def test_local_agent_builds_and_runs():
    """Test that the Local Agent state graph can be built and invoked with a mock LLM."""
    with (
        patch("agents.local.agent.ChatGroq") as mock_llm,
        patch("agents.local.agent.get_neo4j_driver", side_effect=_mock_neo4j_driver),
        patch("agents.local.agent.get_session"),
        patch("agents.local.agent.write_local_signal") as mock_write_signal,
        patch("agents.local.agent.write_skg_signal"),
        patch("agents.local.agent.write_skg_intent"),
        patch("agents.local.agent.log_guardrail_results"),
        patch("langchain_groq.chat_models.ChatGroq") as mock_guardrail_llm,
        patch("monitoring.metrics.agent_run_total"),
        patch("monitoring.metrics.agent_run_duration"),
        patch("monitoring.metrics.agent_tokens_used"),
    ):
        mock_response = MagicMock()
        mock_response.content = "MULTIPLIER: 1.5\nRATIONALE: Increased demand due to festival season"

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
