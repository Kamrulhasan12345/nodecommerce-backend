"""Tests for the Local Seller Agent guardrails — v3 feature-based."""

from datetime import datetime

import pytest

from unittest.mock import AsyncMock, MagicMock, patch


def _mock_driver():
    session = AsyncMock()
    result = AsyncMock()
    result.__aiter__.return_value = iter([])
    result.single = AsyncMock(return_value=None)
    session.run.return_value = result
    driver = MagicMock()
    driver.session.return_value = AsyncMock(__aenter__=AsyncMock(return_value=session), __aexit__=AsyncMock())
    return driver


from agents.local.guardrails import (
    GuardrailResult,
    check_spam,
    check_requested_qty_sanity,
    run_all_guardrails,
)


@pytest.mark.asyncio
async def test_spam_check_legitimate():
    result = await check_spam("need to restock 200 units of rice")
    assert result.passed is True
    assert result.check_type == "spam_filter"


@pytest.mark.asyncio
async def test_spam_check_obvious_spam():
    result = await check_spam("buy now!!! cheap!!!")
    assert result.passed is False
    assert result.check_type == "spam_filter"


@pytest.mark.asyncio
async def test_qty_sanity_normal():
    result = await check_requested_qty_sanity(100.0)
    assert result.passed is True
    assert result.check_type == "requested_qty_sanity"


@pytest.mark.asyncio
async def test_qty_sanity_excessive():
    result = await check_requested_qty_sanity(1e9)
    assert result.passed is False
    assert result.check_type == "requested_qty_sanity"


@pytest.mark.asyncio
async def test_qty_sanity_negative():
    result = await check_requested_qty_sanity(-1.0)
    assert result.passed is False
    assert result.check_type == "requested_qty_sanity"


@pytest.mark.asyncio
async def test_qty_sanity_zero():
    result = await check_requested_qty_sanity(0.0)
    assert result.passed is False
    assert result.check_type == "requested_qty_sanity"


def test_guardrail_result_constructor():
    r = GuardrailResult(passed=True, check_type="test", result="ok")
    assert r.passed is True
    assert r.check_type == "test"
    assert r.result == "ok"


@pytest.mark.asyncio
async def test_run_all_guardrails_passes():
    with (
        patch("agents.local.guardrails.get_neo4j_driver", return_value=_mock_driver()),
        patch("agents.local.guardrails.get_session"),
    ):
        passed, results = await run_all_guardrails(
            raw_input="restock 200 units of rice",
            requested_qty=200.0,
            upazila_id="DHAKA_001",
            product_id="RICE-001",
        )
    assert isinstance(passed, bool)
    assert len(results) >= 2


@pytest.mark.asyncio
async def test_run_all_guardrails_no_location():
    passed, results = await run_all_guardrails(
        raw_input="restock 200 units",
        requested_qty=200.0,
    )
    assert isinstance(passed, bool)
    assert len(results) >= 2
