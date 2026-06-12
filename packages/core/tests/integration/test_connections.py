"""Integration tests that connect to real Docker containers (PG, Redis, Neo4j)."""

import pytest
from sqlalchemy import text

from core.db import get_session
from core.neo4j_client import get_neo4j_driver
from core.redis_client import close_redis, get_redis

pytestmark = pytest.mark.integration


@pytest.mark.asyncio(loop_scope="function")
async def test_db_connect():
    async with get_session() as session:
        result = await session.execute(text("SELECT 1"))
        val = result.scalar()
    assert val == 1


@pytest.mark.asyncio(loop_scope="function")
async def test_db_schema_exists():
    expected_tables = {
        "nodes",
        "products",
        "demand_forecasts",
        "feature_store",
        "central_findings",

        "fulfillment_queue",
        "seller_requests",
    }
    async with get_session() as session:
        result = await session.execute(
            text("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        )
        existing = {row[0] for row in result.fetchall()}
    missing = expected_tables - existing
    assert not missing, f"Missing tables: {missing}"


@pytest.mark.asyncio(loop_scope="function")
async def test_redis_connect():
    r = await get_redis()
    await r.set("test:integration:ping", "pong")
    val = await r.get("test:integration:ping")
    assert val == b"pong"
    await r.delete("test:integration:ping")
    await close_redis()


@pytest.mark.asyncio(loop_scope="function")
async def test_neo4j_connect():
    driver = await get_neo4j_driver()
    async with driver.session(database="neo4j") as session:
        result = await session.run("RETURN 1 AS val")
        record = await result.single()
        assert record is not None
        assert record["val"] == 1
