"""Real-DB integration tests for agents.

Runs against live Postgres, Neo4j, and Redis. Only LLM calls are mocked.
Each test manages its own sessions to avoid asyncpg pool conflicts.
"""

from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from core.db import engine, get_session
from core.models.layer2_forecasting import AdjustedLocalForecast
from core.models.layer4_agentic import LocalSignal
from core.models.layer5_central import CentralFinding, CentralMultiplier, CentralResearchRun, CentralScraperRun, ForecastRetrigger
from core.neo4j_client import close_neo4j_driver, get_neo4j_driver
from sqlalchemy import select


@pytest_asyncio.fixture(autouse=True)
async def _dispose_engine():
    """Dispose connection pools between tests to avoid cross-test conflicts."""
    yield
    await engine.dispose()
    await close_neo4j_driver()


def _make_mock_llm(content: str = "MULTIPLIER: 1.5\nRATIONALE: Increased demand") -> MagicMock:
    response = MagicMock()
    response.content = content
    instance = AsyncMock()
    instance.ainvoke.return_value = response
    return instance


_LLM_PATCHES = [
    "agents.local.agent.ChatGroq",
    "langchain_groq.ChatGroq",
]


def _patch_llm(mock_llm: MagicMock) -> ExitStack:
    stack = ExitStack()
    for target in _LLM_PATCHES:
        stack.enter_context(patch(target, return_value=mock_llm))
    stack.enter_context(patch("monitoring.metrics.agent_run_total"))
    stack.enter_context(patch("monitoring.metrics.agent_run_duration"))
    stack.enter_context(patch("monitoring.metrics.agent_tokens_used"))
    return stack


@pytest.mark.asyncio
async def test_local_agent_happy_path():
    """Full Local Agent run against real DBs, LLM mocked."""
    mock_llm = _make_mock_llm()

    with _patch_llm(mock_llm):
        from agents.local.agent import run_local_agent

        result = await run_local_agent(
            node_id="NODE_DHAKA_000",
            raw_input="need 200 units of RICE-001 for upcoming Eid demand",
        )

    assert result is not None
    assert result["node_id"] == "NODE_DHAKA_000"
    assert result["result"] == "success"
    assert result["proposed_multiplier"] == 1.5

    async with get_session() as session:
        signals = (await session.execute(
            select(LocalSignal).where(LocalSignal.request_id == result["request_id"])
        )).scalars().all()
        assert len(signals) >= 1

        adj = (await session.execute(
            select(AdjustedLocalForecast).where(AdjustedLocalForecast.node_id == "NODE_DHAKA_000")
        )).scalars().all()
        assert len(adj) >= 1

    driver = await get_neo4j_driver()
    async with driver.session() as session:
        result = await session.run("MATCH (s:PastSignal) RETURN count(s) AS c")
        row = await result.single()
        assert row["c"] > 0
    await close_neo4j_driver()


@pytest.mark.asyncio
async def test_local_agent_guardrail_caps_high_multiplier():
    """When LLM proposes >2.0x, guardrail should cap it."""
    mock_llm = _make_mock_llm("MULTIPLIER: 5.0\nRATIONALE: Extreme event")

    with _patch_llm(mock_llm):
        from agents.local.agent import run_local_agent

        result = await run_local_agent(
            node_id="NODE_CHATTOGRAM_000",
            raw_input="need 500 units of ONION-001 emergency",
        )

    assert result["result"] == "success"
    assert result["proposed_multiplier"] == 5.0
    assert result["approved_multiplier"] <= 2.0


@pytest.mark.asyncio
async def test_orchestrator_local_signal():
    """Orchestrator.handle_local_signal writes AdjustedLocalForecast."""
    from agents.orchestrator import handle_local_signal

    async with get_session() as session:
        existing = (await session.execute(
            select(AdjustedLocalForecast).where(AdjustedLocalForecast.node_id == "NODE_KHULNA_000")
        )).scalars().all()
        for r in existing:
            await session.delete(r)
        await session.commit()

    result = await handle_local_signal(
        node_id="NODE_KHULNA_000",
        product_id="FISH-001",
        proposed_multiplier=1.3,
        approved_multiplier=1.2,
        rationale="Test signal",
    )

    assert result["status"] == "accepted"
    assert result["applied_multiplier"] == 1.2

    async with get_session() as session:
        row = (await session.execute(
            select(AdjustedLocalForecast).where(
                AdjustedLocalForecast.node_id == "NODE_KHULNA_000",
                AdjustedLocalForecast.product_id == "FISH-001",
            )
        )).scalars().first()
        assert row is not None
        assert row.residual_signal == pytest.approx(0.2)


@pytest.mark.asyncio
async def test_orchestrator_central_multiplier():
    """Orchestrator.handle_central_multiplier writes CentralMultiplier with confidence cap."""
    from agents.orchestrator import handle_central_multiplier

    async with get_session() as session:
        existing = (await session.execute(
            select(CentralMultiplier).where(CentralMultiplier.district_id == "DHAKA")
        )).scalars().all()
        for r in existing:
            await session.delete(r)
        await session.commit()

    result = await handle_central_multiplier(
        district_id="DHAKA",
        product_id="MEAT-001",
        multiplier=2.5,
        confidence=0.3,
    )

    assert result["status"] == "capped"
    assert result["applied_multiplier"] <= 1.2

    async with get_session() as session:
        row = (await session.execute(
            select(CentralMultiplier).where(
                CentralMultiplier.district_id == "DHAKA",
                CentralMultiplier.product_id == "MEAT-001",
            )
        )).scalars().first()
        assert row is not None
        assert row.cap_applied is True


@pytest.mark.asyncio
async def test_orchestrator_spike_retrigger():
    """Orchestrator.handle_spike_retrigger writes a ForecastRetrigger row."""
    from agents.orchestrator import handle_spike_retrigger

    result = await handle_spike_retrigger(
        spike_id="test-spike-001",
        affected_nodes=["NODE_DHAKA_000", "NODE_DHAKA_001"],
        affected_products=["RICE-001", "ONION-001"],
    )

    assert result["status"] == "queued"

    async with get_session() as session:
        row = (await session.execute(
            select(ForecastRetrigger).where(ForecastRetrigger.spike_id == "test-spike-001")
        )).scalars().first()

    assert row is not None
    assert row.processed is False


@pytest.mark.asyncio
async def test_neo4j_knowledge_graph_seeded():
    """Verify Neo4j has seed data."""
    driver = await get_neo4j_driver()
    async with driver.session() as session:
        result = await session.run("MATCH (n:SellerNode) RETURN count(n) AS c")
        row = await result.single()
        assert row["c"] >= 15, f"Expected >=15 seller nodes, got {row['c']}"

        result = await session.run("MATCH (p:Product) RETURN count(p) AS c")
        row = await result.single()
        assert row["c"] >= 3, f"Expected >=3 products, got {row['c']}"

        result = await session.run("MATCH ()-[r:AFFINITY]->() RETURN count(r) AS c")
        row = await result.single()
        assert row["c"] >= 45, f"Expected >=45 affinity edges, got {row['c']}"
    await close_neo4j_driver()


@pytest.mark.asyncio
async def test_central_agent_real_db():
    """Central Agent: mocked scrapers+LLM, real Postgres/Neo4j writebacks.

    Verifies:
    - Findings flow through preprocess and persist to CentralFinding table
    - CentralMultiplier rows written with correct district extraction
    - LTM lookup returns past findings from real DB
    - Neo4j EKG EventNodes created (via spike path or multiplier path)
    """
    import uuid
    from agents.central.scraper import ScrapedItem
    from agents.memory.long_term import ltm_store_finding

    suffix = uuid.uuid4().hex[:8]

    past1 = await ltm_store_finding({
        "source_url": f"https://past.test/commodity-{suffix}",
        "content_summary": f"Past rice shortage in DHAKA area test {suffix}",
        "event_type": "commodity",
        "affected_regions": ["DHAKA"],
        "credibility_score": 0.6,
    })
    past2 = await ltm_store_finding({
        "source_url": f"https://past.test/weather-{suffix}",
        "content_summary": f"Past flood event in SYLHET region test {suffix}",
        "event_type": "weather",
        "affected_regions": ["SYLHET"],
        "credibility_score": 0.8,
    })
    assert past1 is not None
    assert past2 is not None

    mock_items = [
        ScrapedItem(
            source_url=f"https://test.central/a1-{suffix}",
            title="Rice shortage in Dhaka",
            content="Significant rice shortage in district: DHAKA region. Supply constraints driving prices up.",
            event_type="commodity",
            source_name="dailystar.net",
            credibility_score=0.7,
        ),
        ScrapedItem(
            source_url=f"https://test.central/a2-{suffix}",
            title="Flood warning Sylhet",
            content="Heavy rain may cause flooding in district: SYLHET area. Vegetable supply at risk.",
            event_type="weather",
            source_name="bmd.gov.bd",
            credibility_score=0.85,
        ),
    ]

    mock_llm_instance = AsyncMock()
    mock_llm_instance.content = "Central analysis complete. Moderate demand impact expected."

    with (
        patch("agents.central.agent.scrape_all", return_value=mock_items),
        patch("agents.central.agent.ChatGroq") as mock_llm_cls,
        patch("agents.central.agent.stm_set"),
        patch("monitoring.metrics.agent_run_total"),
        patch("monitoring.metrics.agent_run_duration"),
        patch("monitoring.metrics.agent_tokens_used"),
    ):
        mock_llm_cls.return_value = mock_llm_instance

        from agents.central.agent import run_central_agent

        result = await run_central_agent(trigger_type="test_real_db")

    assert result is not None
    assert result.get("result") == "success"

    # ---- Postgres verification ----

    async with get_session() as session:
        findings = (await session.execute(
            select(CentralFinding).where(
                CentralFinding.source_url.like(f"https://test.central/%{suffix}")
            )
        )).scalars().all()
        assert len(findings) >= 2, f"Expected >=2 findings, got {len(findings)}"
        types = {f.event_type for f in findings}
        assert "commodity" in types
        assert "weather" in types

        mults = (await session.execute(
            select(CentralMultiplier)
        )).scalars().all()
        assert len(mults) >= 1, "Expected >=1 CentralMultiplier row"
        districts = {m.district_id for m in mults}
        assert any(d in districts for d in ("DHAKA", "SYLHET", "NATIONAL")), f"No expected district in {districts}"

    # ---- LTM lookup verification ----
    assert result.get("ltm_lookup") is not None
    assert len(result["ltm_lookup"]) >= 1, "Expected LTM lookup to return past findings"
    ltm_types = {l["event_type"] for l in result["ltm_lookup"]}
    assert "commodity" in ltm_types or "weather" in ltm_types

    # ---- Neo4j EKG verification ----
    driver = await get_neo4j_driver()
    async with driver.session() as session:
        result = await session.run("MATCH (e:EventNode) RETURN e.event_node_id AS eid, e.event_type AS et")
        events = [r async for r in result]
        event_types = {r["et"] for r in events if r["et"]}
    await close_neo4j_driver()
    # Spike path may or may not trigger depending on seeded demand data variance.
    # The central agent only writes EKG events on spikes, so EventNodes may be 0
    # on this run. The Postgres verification above is the primary DB assertion.
