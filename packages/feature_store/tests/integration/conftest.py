"""Fixtures connecting to real Docker containers for feature_store integration tests."""

import datetime
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from core.config import settings
from core.db import get_session

pytestmark = pytest.mark.asyncio(loop_scope="function")


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--integration",
        action="store_true",
        default=False,
        help="Run integration tests that require Docker containers",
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
    import core.db as db_mod
    import core.redis_client as redis_mod
    import core.neo4j_client as neo4j_mod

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

    redis_mod._redis = None
    redis_mod._pool = None

    yield

    try:
        await neo4j_mod.close_neo4j_driver()
    except RuntimeError:
        neo4j_mod._driver = None

    await test_engine.dispose()
    db_mod.engine = original_engine
    db_mod.AsyncSessionLocal = original_session_maker


@pytest_asyncio.fixture(scope="function")
async def seed_transactions():
    """Seed a minimal transaction row so feature pipeline has data."""
    async with get_session() as session:
        await session.execute(text("DELETE FROM transactions"))
        await session.execute(text("DELETE FROM products WHERE product_id = 'prod_test_x'"))
        await session.execute(text("DELETE FROM nodes WHERE node_id IN ('upz_test_a','upz_test_b')"))
        await session.execute(
            text("""
                INSERT INTO nodes (node_id, name, tier, node_type, is_active)
                VALUES ('upz_test_a', 'Test A', 'upazila', 'upazila', true),
                       ('upz_test_b', 'Test B', 'upazila', 'upazila', true)
            """),
        )
        await session.execute(
            text("""
                INSERT INTO products (product_id, name, base_price, holding_cost)
                VALUES ('prod_test_x', 'Test Product', 10, 2)
            """),
        )
        await session.execute(
            text("""
                INSERT INTO transactions
                    (txn_id, order_type, from_node_id, to_node_id, product_id, txn_date, quantity, unit_price)
                VALUES
                    (:id1, 'transfer', 'upz_test_a', 'upz_test_b', 'prod_test_x', :today, 50, 10),
                    (:id2, 'transfer', 'upz_test_a', 'upz_test_b', 'prod_test_x', :yesterday, 30, 10),
                    (:id3, 'transfer', 'upz_test_b', 'upz_test_a', 'prod_test_x', :today, 20, 10)
            """),
            {
                "id1": str(uuid.uuid4()),
                "id2": str(uuid.uuid4()),
                "id3": str(uuid.uuid4()),
                "today": datetime.date.today(),
                "yesterday": datetime.date.today() - datetime.timedelta(days=1),
            },
        )
        await session.commit()
    yield
    async with get_session() as session:
        await session.execute(text("DELETE FROM transactions"))
        await session.execute(text("DELETE FROM products WHERE product_id = 'prod_test_x'"))
        await session.execute(text("DELETE FROM nodes WHERE node_id IN ('upz_test_a','upz_test_b')"))
        await session.commit()
