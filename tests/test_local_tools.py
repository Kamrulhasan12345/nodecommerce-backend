"""Tests for the Local Seller Agent MCP tools."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_check_inventory_no_results():
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = []

    mock_session = AsyncMock()
    mock_session.execute.return_value = mock_result

    with patch("agents.local.tools.get_session") as mock_get_session:
        mock_get_session.return_value.__aenter__.return_value = mock_session

        from agents.local.tools import check_inventory
        result = await check_inventory("node-1")

    assert result["node_id"] == "node-1"
    assert result["stock"] == []
    assert "message" in result


@pytest.mark.asyncio
async def test_check_inventory_with_product():
    mock_item = MagicMock()
    mock_item.product_id = "RICE-001"
    mock_item.current_stock = 100
    mock_item.last_updated.isoformat.return_value = "2026-06-01T00:00:00"

    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [mock_item]

    mock_session = AsyncMock()
    mock_session.execute.return_value = mock_result

    with patch("agents.local.tools.get_session") as mock_get_session:
        mock_get_session.return_value.__aenter__.return_value = mock_session

        from agents.local.tools import check_inventory
        result = await check_inventory("node-1", "RICE-001")

    assert result["node_id"] == "node-1"
    assert len(result["stock"]) == 1
    assert result["stock"][0]["product_id"] == "RICE-001"
    assert result["stock"][0]["current_stock"] == 100


@pytest.mark.asyncio
async def test_check_inventory_with_product_filter():
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = []

    mock_session = AsyncMock()
    mock_session.execute.return_value = mock_result

    with patch("agents.local.tools.get_session") as mock_get_session:
        mock_get_session.return_value.__aenter__.return_value = mock_session

        from agents.local.tools import check_inventory
        result = await check_inventory("node-1", "NONEXISTENT")

    assert result["stock"] == []


@pytest.mark.asyncio
async def test_get_competitor_price():
    mock_product = MagicMock()
    mock_product.name = "Basmati Rice"

    mock_row = MagicMock()
    mock_row.avg_price = 120.50

    mock_result = MagicMock()
    mock_result.one_or_none.return_value = mock_row

    mock_session = AsyncMock()
    mock_session.execute.return_value = mock_result
    mock_session.get = AsyncMock(return_value=mock_product)

    with patch("agents.local.tools.get_session") as mock_get_session:
        mock_get_session.return_value.__aenter__.return_value = mock_session

        from agents.local.tools import get_competitor_price
        result = await get_competitor_price("RICE-001")

    assert result["product_id"] == "RICE-001"
    assert result["product_name"] == "Basmati Rice"
    assert result["avg_market_price"] == 120.50


@pytest.mark.asyncio
async def test_get_competitor_price_no_data():
    mock_result = MagicMock()
    mock_result.one_or_none.return_value = None

    mock_session = AsyncMock()
    mock_session.execute.return_value = mock_result
    mock_session.get = AsyncMock(return_value=None)

    with patch("agents.local.tools.get_session") as mock_get_session:
        mock_get_session.return_value.__aenter__.return_value = mock_session

        from agents.local.tools import get_competitor_price
        result = await get_competitor_price("UNKNOWN")

    assert result["product_id"] == "UNKNOWN"
    assert result["avg_market_price"] is None
