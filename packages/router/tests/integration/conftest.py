"""Fixtures connecting to real Docker containers (PG, Redis, Neo4j)."""

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from core.config import settings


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
    """Replace the shared module-level engine with a NullPool engine."""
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

    redis_mod._redis = None
    redis_mod._pool = None

    import core.neo4j_client as neo4j_mod

    yield

    try:
        await neo4j_mod.close_neo4j_driver()
    except RuntimeError:
        neo4j_mod._driver = None

    await test_engine.dispose()
    db_mod.engine = original_engine
    db_mod.AsyncSessionLocal = original_session_maker
