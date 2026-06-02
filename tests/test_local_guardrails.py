"""Tests for the Local Seller Agent guardrails."""

from datetime import datetime

import pytest

from agents.local.guardrails import check_cap, check_outlier, run_all_guardrails, GuardrailResult


@pytest.mark.asyncio
async def test_check_cap_within_limit():
    result = await check_cap(1.5)
    assert result.passed is True
    assert result.check_type == "cap_check"


@pytest.mark.asyncio
async def test_check_cap_exceeds():
    result = await check_cap(5.0)
    assert result.passed is False
    assert result.check_type == "cap_check"


@pytest.mark.asyncio
async def test_check_outlier_insufficient_history():
    result = await check_outlier(2.0, [])
    assert result.passed is True


@pytest.mark.asyncio
async def test_check_outlier_single_value():
    result = await check_outlier(2.0, [1.0])
    assert result.passed is True


@pytest.mark.asyncio
async def test_check_outlier_within_threshold():
    result = await check_outlier(1.1, [1.0, 1.0, 1.0])
    assert result.passed is True


@pytest.mark.asyncio
async def test_check_outlier_exceeds_threshold():
    result = await check_outlier(5.0, [1.0, 1.0, 1.0, 1.0, 1.0])
    assert result.passed is False


def test_guardrail_result_constructor():
    r = GuardrailResult(passed=True, check_type="test", result="ok", cap_applied=None)
    assert r.passed is True
    assert r.check_type == "test"
    assert r.result == "ok"
    assert r.cap_applied is None


def test_guardrail_result_with_cap():
    r = GuardrailResult(passed=False, check_type="test", result="capped", cap_applied=2.0)
    assert r.passed is False
    assert r.cap_applied == 2.0


@pytest.mark.asyncio
async def test_run_all_guardrails_passes():
    passed, results = await run_all_guardrails(
        raw_input="legitimate request",
        proposed_multiplier=1.2,
        past_signals=[],
    )
    assert isinstance(passed, bool)
    assert len(results) >= 1
    assert all(isinstance(r, GuardrailResult) for r in results)


@pytest.mark.asyncio
async def test_cap_local_multiplier_threshold():
    result = await check_cap(1.0)
    assert result.passed is True


@pytest.mark.asyncio
async def test_run_all_guardrails_with_district_and_product():
    passed, results = await run_all_guardrails(
        raw_input="legitimate request for rice",
        proposed_multiplier=1.0,
        past_signals=[1.0, 1.0, 1.0],
        district_id="DHAKA",
        product_id="RICE-001",
    )
    assert isinstance(passed, bool)
    assert len(results) >= 1
    for r in results:
        assert isinstance(r, GuardrailResult)
        assert r.check_type in ("spam_filter", "outlier_check", "cap_check", "macro_collision")
