"""Fixtures connecting to real Docker containers (PG, Redis, Neo4j, external APIs)."""

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from core.config import settings
from core.db import get_session
from core.neo4j_client import get_neo4j_driver
from core.redis_client import get_redis


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--integration",
        action="store_true",
        default=False,
        help="Run integration tests that require Docker containers and external APIs",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--integration"):
        return
    skip_integration = pytest.mark.skip(reason="pass --integration to run")
    for item in items:
        if "integration" in item.keywords:
            item.add_marker(skip_integration)


@pytest_asyncio.fixture(autouse=True, scope="function")
async def _isolated_db():
    """Replace the shared module-level engine with a NullPool engine.

    The default engine uses a connection pool (pool_size=10). When
    asyncio_default_fixture_loop_scope = "session", the same event loop
    is shared across all tests, and asyncpg connections returned to the
    pool can retain in-progress greenlet operations — causing
    "another operation is in progress" errors on the next test.

    NullPool creates a fresh connection per session and fully disposes
    it on close, eliminating cross-test connection state leaks.
    """
    import core.db as db_mod

    original_engine = db_mod.engine
    original_session_maker = db_mod.AsyncSessionLocal

    test_engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
    db_mod.engine = test_engine
    db_mod.AsyncSessionLocal = async_sessionmaker(
        test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    import core.redis_client as redis_mod
    import core.neo4j_client as neo4j_mod

    # Reset Redis singleton so a new pool is created on this test's event loop
    redis_mod._redis = None
    redis_mod._pool = None

    from sqlalchemy import text

    async with db_mod.AsyncSessionLocal() as session:
        await session.execute(text("TRUNCATE TABLE central_findings CASCADE"))
        await session.commit()

    yield

    # Close Neo4j driver gracefully (loop may already be closed)
    try:
        await neo4j_mod.close_neo4j_driver()
    except RuntimeError:
        neo4j_mod._driver = None

    await test_engine.dispose()
    db_mod.engine = original_engine
    db_mod.AsyncSessionLocal = original_session_maker


@pytest_asyncio.fixture(scope="function")
async def http_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(20.0))


@pytest_asyncio.fixture
async def redis_client():
    r = await get_redis()
    yield r


@pytest_asyncio.fixture
async def neo4j_driver():
    driver = await get_neo4j_driver()
    yield driver
