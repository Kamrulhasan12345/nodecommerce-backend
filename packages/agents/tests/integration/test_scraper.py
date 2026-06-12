"""Integration tests for the scraper — hits real APIs and verifies real data."""

import pytest

pytestmark = pytest.mark.asyncio

from agents.central.scraper import (
    _scrape_bmd,
    _scrape_dailystar,
    _scrape_prothomalo,
    get_pcode_by_latlon,
    scrape_all,
)


@pytest.mark.integration
class TestDailyStar:
    async def test_rss_business_returns_items(self, http_client):
        items = await _scrape_dailystar(http_client)
        assert len(items) > 0, "Daily Star RSS should return at least one item"
        for item in items:
            assert item.source_url.startswith("https://www.thedailystar.net")
            assert item.title
            assert item.content
            assert item.source_name == "dailystar.net"

    async def test_rss_dedup_by_url(self, http_client):
        items = await _scrape_dailystar(http_client)
        urls = [i.source_url for i in items]
        assert len(urls) == len(set(urls)), "Duplicate URLs found in Daily Star results"


@pytest.mark.integration
class TestProthomalo:
    async def test_search_api_returns_items(self, http_client):
        items = await _scrape_prothomalo(http_client)
        assert len(items) > 0, "Prothom Alo API should return at least one item"
        for item in items:
            assert item.source_url
            assert item.title
            assert item.content
            assert item.source_name == "prothomalo.com"

    async def test_search_api_dedup_by_id(self, http_client):
        items = await _scrape_prothomalo(http_client)
        urls = [i.source_url for i in items]
        assert len(urls) == len(set(urls)), "Duplicate URLs found in Prothom Alo results"


@pytest.mark.integration
class TestBMD:
    @pytest.mark.xfail(strict=False, reason="BMD API may return 0 alerts when no active weather")
    async def test_weather_forecast_returns_items(self, http_client):
        items = await _scrape_bmd(http_client)
        assert len(items) > 0, "BMD should return weather forecast items"
        for item in items:
            assert item.source_url
            assert item.title
            assert item.content
            assert item.source_name == "bmd.gov.bd"
            assert "forecast" in item.event_type


@pytest.mark.integration
class TestScrapeAll:
    async def test_all_sources_return_items(self):
        items = await scrape_all()
        assert len(items) > 0, "scrape_all should return items from at least one source"
        sources = {i.source_name for i in items}
        assert len(sources) > 0

    async def test_all_items_have_required_fields(self):
        items = await scrape_all()
        for item in items:
            assert item.source_url
            assert item.title
            assert item.content
            assert item.source_name
            assert item.event_type
            assert 0 <= item.credibility_score <= 1
