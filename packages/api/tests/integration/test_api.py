"""Integration tests for the API endpoints (require Docker containers)."""

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")


class TestHealth:
    async def test_health_endpoint(self, client):
        response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "version": "0.1.0"}


class TestForecast:
    async def test_forecast_missing_token(self, client):
        response = await client.get("/forecast/X/Y")
        assert response.status_code == 401

    async def test_forecast_invalid_token(self, client):
        headers = {"Authorization": "Bearer invalid-token"}
        response = await client.get("/forecast/X/Y", headers=headers)
        assert response.status_code == 401
        assert "detail" in response.json()

    async def test_forecast_no_data(self, client):
        headers = {"Authorization": "Bearer nodecommerce-dev-token"}
        response = await client.get("/forecast/node1/RICE-001?horizon=7", headers=headers)
        assert response.status_code == 404
        assert "detail" in response.json()
