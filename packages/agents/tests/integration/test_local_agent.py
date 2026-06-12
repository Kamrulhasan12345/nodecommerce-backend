"""Integration tests for the Local Seller Agent with real DB and Groq LLM.

These tests hit real PostgreSQL, Neo4j, and the Groq API.
The _isolated_db fixture (autouse) provides a NullPool engine to
prevent connection-pool contention across async tests.
"""

import pytest

pytestmark = pytest.mark.asyncio(loop_scope="function")


@pytest.mark.integration
async def test_local_agent_happy_path(neo4j_driver):
    """Run the full local agent with real Groq LLM, verify request_id returned."""
    from agents.local.agent import _default_state, run_local_agent

    node_id = "test-node-001"
    raw_input = "need 100 units of RICE-001 for Eid festival"

    state = _default_state(node_id, raw_input)
    assert state["node_id"] == node_id
    assert state["raw_input"] == raw_input
    assert state["request_id"] is not None

    result = await run_local_agent(node_id=node_id, raw_input=raw_input)

    assert result["request_id"] is not None
    assert result["node_id"] == node_id
    assert result["result"] == "success"
