"""Integration tests for the Central Research Agent ReAct loop.

These tests use mocked LLM responses and scrapers.
"""

from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_central_agent_builds_and_runs():
    """Test that the Central Agent state graph can be built and invoked."""
    with (
        patch("agents.central.agent.ChatGroq") as mock_llm,
        patch("agents.central.agent.scrape_all", return_value=[]),
        patch("agents.central.agent.preprocess", return_value=[]),
        patch("agents.central.agent.ltm_lookup_similar", return_value=[]),
        patch("agents.central.agent.detect_spikes", return_value=[]),
        patch("agents.central.agent.record_spikes", return_value=[]),
        patch("agents.central.agent.stm_set"),
        patch("agents.central.agent.ltm_log_scraper_run"),
        patch("agents.central.agent.ltm_log_research_run"),
        patch("agents.central.agent.write_central_findings", return_value=[]),
        patch("agents.central.agent.write_central_multiplier"),
        patch("agents.central.agent.write_ekg_event"),
        patch("monitoring.metrics.agent_run_total"),
        patch("monitoring.metrics.agent_run_duration"),
        patch("monitoring.metrics.agent_tokens_used"),
    ):
        mock_instance = AsyncMock()
        mock_instance.content = "Analysis complete for all findings."
        mock_llm.return_value = mock_instance

        from agents.central.agent import run_central_agent
        result = await run_central_agent(trigger_type="test")

    assert result is not None
    assert result.get("run_id") is not None
    assert result.get("result") == "success"


@pytest.mark.asyncio
async def test_central_agent_default_state():
    from agents.central.agent import _default_state

    state = _default_state(trigger_type="scheduled")
    assert state["trigger_type"] == "scheduled"
    assert state["iteration"] == 0
    assert state["tokens_used"] == 0
    assert state["result"] is None


@pytest.mark.asyncio
async def test_central_agent_with_spikes():
    """Test the agent handles spike detection results."""
    with (
        patch("agents.central.agent.ChatGroq") as mock_llm,
        patch("agents.central.agent.scrape_all", return_value=[]),
        patch("agents.central.agent.preprocess", return_value=[]),
        patch("agents.central.agent.ltm_lookup_similar", return_value=[]),
        patch("agents.central.agent.detect_spikes", return_value=[{"event_node_id": "test", "z_score": 4.5}]),
        patch("agents.central.agent.record_spikes", return_value=["retrigger-1"]),
        patch("agents.central.agent.stm_set"),
        patch("agents.central.agent.ltm_log_scraper_run"),
        patch("agents.central.agent.ltm_log_research_run"),
        patch("agents.central.agent.write_central_findings", return_value=[]),
        patch("agents.central.agent.write_central_multiplier"),
        patch("agents.central.agent.write_ekg_event"),
        patch("monitoring.metrics.agent_run_total"),
        patch("monitoring.metrics.agent_run_duration"),
        patch("monitoring.metrics.agent_tokens_used"),
    ):
        mock_instance = AsyncMock()
        mock_instance.content = "Spikes detected and analyzed."
        mock_llm.return_value = mock_instance

        from agents.central.agent import run_central_agent
        result = await run_central_agent(trigger_type="spike_test")

    assert result is not None
    assert result.get("result") == "success"
