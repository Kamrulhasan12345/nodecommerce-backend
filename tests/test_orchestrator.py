"""Tests for the Agent Orchestrator."""

from unittest.mock import patch

import pytest


@pytest.mark.asyncio
async def test_handle_local_signal():
    with patch("agents.orchestrator.get_session"):
        from agents.orchestrator import handle_local_signal
        result = await handle_local_signal(
            node_id="node-1",
            product_id="RICE-001",
            proposed_multiplier=1.5,
            approved_multiplier=1.3,
            rationale="Festival demand",
        )

    assert result["status"] == "accepted"
    assert result["node_id"] == "node-1"
    assert result["product_id"] == "RICE-001"
    assert result["applied_multiplier"] == 1.3


@pytest.mark.asyncio
async def test_handle_central_multiplier():
    with (
        patch("agents.orchestrator.get_session"),
        patch("agents.central.guardrails.apply_confidence_cap", return_value=(1.5, "medium", False)),
    ):
        from agents.orchestrator import handle_central_multiplier
        result = await handle_central_multiplier(
            district_id="DHAKA",
            product_id="RICE-001",
            multiplier=1.5,
            confidence=0.6,
            horizon=7,
        )

    assert result["district_id"] == "DHAKA"
    assert result["product_id"] == "RICE-001"
    assert result["applied_multiplier"] == 1.5


@pytest.mark.asyncio
async def test_handle_central_multiplier_capped():
    with (
        patch("agents.orchestrator.get_session"),
        patch("agents.central.guardrails.apply_confidence_cap", return_value=(1.2, "low", True)),
    ):
        from agents.orchestrator import handle_central_multiplier
        result = await handle_central_multiplier(
            district_id="SYLHET",
            product_id="FISH-001",
            multiplier=3.0,
            confidence=0.3,
        )

    assert result["status"] == "capped"
    assert result["applied_multiplier"] == 1.2
    assert result["confidence_tier"] == "low"
