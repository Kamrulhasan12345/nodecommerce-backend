"""Tests for health and system endpoints (require PostgreSQL)."""

import pytest


@pytest.mark.skip(reason="Requires PostgreSQL (SQLite cannot compile JSONB/ARRAY types)")
@pytest.mark.asyncio
async def test_health_check(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["version"] == "0.1.0"


@pytest.mark.skip(reason="Requires PostgreSQL")
@pytest.mark.asyncio
async def test_forecast_missing_token(client):
    response = await client.get("/forecast/node1/product1")
    assert response.status_code == 403


@pytest.mark.skip(reason="Requires PostgreSQL")
@pytest.mark.asyncio
async def test_forecast_with_token_no_data(client):
    headers = {"Authorization": "Bearer nodecommerce-dev-token"}
    response = await client.get(
        "/forecast/node1/product1?horizon=7",
        headers=headers,
    )
    assert response.status_code == 404
    data = response.json()
    assert "detail" in data
