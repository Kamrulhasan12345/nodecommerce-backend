"""Real-DB integration tests for agents (SKIPPED — requires live DB).

These tests require running Postgres, Neo4j, and Redis.
"""

import pytest


@pytest.mark.skip(reason="Requires real Postgres/Neo4j/Redis")
class TestRealDBAgents:
    async def test_local_agent_happy_path(self):
        pass

    async def test_orchestrator_local_signal(self):
        pass

    async def test_neo4j_knowledge_graph_seeded(self):
        pass

    async def test_central_agent_real_db(self):
        pass
