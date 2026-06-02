from neo4j import AsyncDriver, AsyncGraphDatabase

from core.config import settings

_driver: AsyncDriver | None = None

async def get_neo4j_driver() -> AsyncDriver:
    global _driver
    if _driver is None:
        auth = (settings.NEO4J_USER, settings.NEO4J_PASSWORD) if settings.NEO4J_PASSWORD else None
        _driver = AsyncGraphDatabase.driver(
            settings.NEO4J_URI,
            auth=auth
        )
    return _driver

async def close_neo4j_driver():
    global _driver
    if _driver is not None:
        try:
            await _driver.close()
        except AttributeError:
            pass  # ProactorSocket closed on Windows; driver already disposed
        _driver = None