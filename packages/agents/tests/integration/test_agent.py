"""Integration tests for the full Central Agent pipeline with real dependencies.

These tests hit real external APIs, real databases (PG, Redis, Neo4j),
and the real Groq LLM.
"""

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")

from agents.central.agent import (
    _default_state,
    build_central_agent,
    ltm_lookup,
    preprocess_items,
    scrape_news,
    write_results,
)
from agents.central.preprocessor import preprocess
from agents.central.scraper import scrape_all, ScrapedItem


@pytest.mark.integration
class TestScrapeStep:
    async def test_scrape_news_in_state(self):
        state = _default_state("test")
        result = await scrape_news(state)
        assert result["scraped_items"] is not None
        assert len(result["scraped_items"]) > 0
        assert result["run_id"] == state["run_id"]


@pytest.mark.integration
class TestPreprocessStep:
    async def test_preprocess_with_real_scraper_output(self):
        items = await scrape_all()
        parsed = [ScrapedItem(**i.model_dump()) for i in items]
        findings = await preprocess(parsed)

        assert len(findings) > 0
        for f in findings:
            assert "source_url" in f
            assert "content_summary" in f
            assert "event_type" in f
            assert f["credibility_score"] > 0

    async def test_preprocess_dedup_existing_urls(self):
        items = await scrape_all()
        parsed = [ScrapedItem(**i.model_dump()) for i in items]

        first = await preprocess(parsed)
        second = await preprocess(parsed)
        assert len(second) <= len(first)

    async def test_preprocess_updates_state(self):
        state = _default_state("test")
        state["scraped_items"] = [i.model_dump() for i in await scrape_all()]
        result = await preprocess_items(state)
        assert result["findings"] is not None
        assert len(result["findings"]) > 0


@pytest.mark.integration
class TestLTMStep:
    async def test_ltm_lookup_returns_results(self):
        state = _default_state("test")
        state["findings"] = [{
            "event_type": "commodity",
            "content_summary": "rice prices rising",
            "credibility_score": 0.7,
        }]
        result = await ltm_lookup(state)
        assert "ltm_lookup" in result


@pytest.mark.integration
class TestWriteStep:
    async def test_write_results_persists_data(self):
        items = await scrape_all()
        parsed = [ScrapedItem(**i.model_dump()) for i in items]
        findings = await preprocess(parsed)
        state = _default_state("test")
        state["findings"] = findings
        state["event_features"] = []
        state["spikes"] = []

        result = await write_results(state)
        assert result["result"] == "success"


@pytest.mark.integration
class TestFullAgent:
    async def test_full_agent_end_to_end(self):
        agent = build_central_agent()
        initial = _default_state("test")
        result = await agent.ainvoke(initial)

        assert result["result"] == "success"
        assert result["scraped_items"] is not None
        assert len(result["scraped_items"]) > 0
        assert result["findings"] is not None
        assert len(result["findings"]) > 0
        assert "ltm_lookup" in result
        assert result["tokens_used"] > 0

    async def test_full_agent_run_id_unique(self):
        agent = build_central_agent()
        r1 = await agent.ainvoke(_default_state("test"))
        r2 = await agent.ainvoke(_default_state("test"))
        assert r1["run_id"] != r2["run_id"]


@pytest.mark.integration
class TestScraperPlusPreprocessorPipeline:
    async def test_scrape_then_preprocess(self):
        items = await scrape_all()
        assert len(items) > 0

        parsed = [ScrapedItem(**i.model_dump()) for i in items]
        findings = await preprocess(parsed)
        assert len(findings) > 0
        assert len(findings) <= len(items)

        for f in findings:
            assert f["source_url"]
            assert f["content_summary"]
            assert f["event_type"] in ("commodity", "weather", "general")
            assert 0 <= f["credibility_score"] <= 1
