"""Unit tests for Local Agent guardrails — pure logic, no Docker needed."""

import pytest

from agents.local.guardrails import (
    GuardrailResult,
    check_spam,
    check_requested_qty_sanity,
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
