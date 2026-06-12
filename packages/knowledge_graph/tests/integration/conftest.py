"""Fixtures connecting to real Neo4j Docker container for EKG integration tests."""

import pytest
import pytest_asyncio
from neo4j import AsyncGraphDatabase

from core.config import settings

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


@pytest_asyncio.fixture(scope="function")
async def neo4j_driver():
    auth = (settings.NEO4J_USER, settings.NEO4J_PASSWORD) if settings.NEO4J_PASSWORD else None
    driver = AsyncGraphDatabase.driver(settings.NEO4J_URI, auth=auth)
    yield driver
    try:
        await driver.close()
    except RuntimeError:
        pass
