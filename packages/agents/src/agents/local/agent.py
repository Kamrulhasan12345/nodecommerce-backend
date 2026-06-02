"""Local Seller Agent — LangGraph ReAct loop."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from core.config import settings
from core.db import get_session
from core.models.layer2_forecasting import AdjustedLocalForecast
from core.neo4j_client import get_neo4j_driver
from langchain_groq import ChatGroq
from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from agents.config import agent_settings
from agents.local.graph_rag import retrieve_seller_context
from agents.local.guardrails import log_guardrail_results, run_all_guardrails
from agents.local.ingestion import parse_seller_request
from agents.local.kg_writeback import write_local_signal, write_skg_intent, write_skg_signal

logger = structlog.get_logger(__name__)


class LocalAgentState(TypedDict):
    request_id: str
    node_id: str
    product_id: str | None
    raw_input: str
    parsed: dict[str, Any] | None
    context: str
    proposed_multiplier: float | None
    approved_multiplier: float | None
    guardrail_status: str
    rationale: str
    iteration: int
    max_iterations: int
    messages: list[dict[str, str]]
    result: str | None


def _llm() -> ChatGroq:
    return ChatGroq(model=settings.GROQ_MODEL, temperature=0, api_key=settings.GROQ_API_KEY)


def _default_state(node_id: str, raw_input: str) -> LocalAgentState:
    return {
        "request_id": str(uuid.uuid4()),
        "node_id": node_id,
        "product_id": None,
        "raw_input": raw_input,
        "parsed": None,
        "context": "",
        "proposed_multiplier": None,
        "approved_multiplier": None,
        "guardrail_status": "pending",
        "rationale": "",
        "iteration": 0,
        "max_iterations": agent_settings.LOCAL_AGENT_MAX_ITERATIONS,
        "messages": [],
        "result": None,
    }


async def ingest(state: LocalAgentState) -> LocalAgentState:
    """Step 1: Parse the seller request."""
    parsed = parse_seller_request(state["node_id"], state["raw_input"])
    return {
        **state,
        "parsed": parsed.model_dump(),
        "product_id": parsed.parsed_sku,
        "messages": state["messages"] + [{"role": "system", "content": f"Parsed request: SKU={parsed.parsed_sku}, Qty={parsed.parsed_qty}"}],
    }


async def retrieve_context(state: LocalAgentState) -> LocalAgentState:
    """Step 2: Retrieve GraphRAG context for the seller."""
    driver = await get_neo4j_driver()
    ctx = await retrieve_seller_context(driver, state["node_id"])
    context_str = ctx.to_llm_context()
    return {
        **state,
        "context": context_str,
        "messages": state["messages"] + [{"role": "system", "content": f"Seller context retrieved ({len(context_str)} chars)"}],
    }


async def reason(state: LocalAgentState) -> LocalAgentState:
    """Step 3: LLM reasoning — propose a multiplier and rationale."""
    llm = _llm()

    prompt = f"""You are a Local Seller Agent in a Bangladesh demand forecasting system.
A seller at node {state['node_id']} has made a request.

Parsed request: {state.get('parsed', {})}
Seller context: {state['context'][:1500]}

Based on the seller's request and context:
1. What adjustment multiplier (0.5x to {agent_settings.LOCAL_AGENT_MULTIPLIER_CAP}x) would you propose for this product's forecast?
2. What is your rationale?

Respond in this format:
MULTIPLIER: <float>
RATIONALE: <text>"""

    response = await llm.ainvoke(prompt)
    content = response.content

    multiplier = None
    rationale = ""
    for line in content.split("\n"):
        if line.upper().startswith("MULTIPLIER:"):
            try:
                multiplier = float(line.split(":", 1)[1].strip())
            except ValueError:
                multiplier = 1.0
        elif line.upper().startswith("RATIONALE:"):
            rationale = line.split(":", 1)[1].strip()

    return {
        **state,
        "proposed_multiplier": multiplier or 1.0,
        "rationale": rationale or content[:200],
        "iteration": state["iteration"] + 1,
        "messages": state["messages"] + [{"role": "assistant", "content": f"Proposed multiplier: {multiplier}"}],
    }


async def guardrail(state: LocalAgentState) -> LocalAgentState:
    """Step 4: Run guardrail checks on the proposed multiplier."""
    proposed = state["proposed_multiplier"] or 1.0

    district_id = None
    if state.get("parsed"):
        district_id = state["parsed"].get("district_id")

    passed_all, results = await run_all_guardrails(
        raw_input=state["raw_input"],
        proposed_multiplier=proposed,
        past_signals=[],
        district_id=district_id,
        product_id=state.get("product_id"),
    )

    cap = agent_settings.LOCAL_AGENT_MULTIPLIER_CAP
    for r in results:
        if r.cap_applied is not None:
            cap = r.cap_applied
            break

    signal_id = await write_local_signal(
        node_id=state["node_id"],
        product_id=state.get("product_id") or "unknown",
        request_id=state["request_id"],
        proposed_multiplier=proposed,
        approved_multiplier=proposed if passed_all else min(proposed, cap),
        guardrail_status="passed" if passed_all else "capped",
        rationale=state.get("rationale", ""),
        valid_from=datetime.now(UTC),
        valid_to=datetime.now(UTC),
    )

    await log_guardrail_results(signal_id, results)

    approved = proposed if passed_all else min(proposed, cap)
    return {
        **state,
        "approved_multiplier": approved,
        "guardrail_status": "passed" if passed_all else "capped",
    }


async def writeback(state: LocalAgentState) -> LocalAgentState:
    """Step 5: Write results back to SKG and Postgres."""
    approved = state.get("approved_multiplier") or state.get("proposed_multiplier") or 1.0
    product_id = state.get("product_id") or "unknown"
    rationale = state.get("rationale", "No rationale provided")

    await write_skg_signal(
        node_id=state["node_id"],
        product_id=product_id,
        multiplier=approved,
        rationale=rationale,
        approved=True,
    )

    if state.get("parsed") and state["parsed"].get("parsed_qty") and product_id != "unknown":
        await write_skg_intent(
            node_id=state["node_id"],
            product_id=product_id,
            qty=state["parsed"]["parsed_qty"],
            valid_from=datetime.now(UTC),
            valid_to=datetime.now(UTC),
        )

    async with get_session() as session:
        await session.merge(AdjustedLocalForecast(
            node_id=state["node_id"],
            product_id=product_id,
            p90_local_base=0.0,
            residual_signal=approved - 1.0,
            p90_local_adj=0.0,
            macro_collision_checked=state["guardrail_status"] != "capped",
        ))

    return {
        **state,
        "result": "success",
        "messages": state["messages"] + [{"role": "system", "content": f"Writeback complete. Approved multiplier: {approved}"}],
    }


def should_continue(state: LocalAgentState) -> str:
    """Decision node: continue reasoning or writeback."""
    if state["iteration"] >= state["max_iterations"]:
        return "writeback"
    if state["proposed_multiplier"] is None:
        return "reason"
    return "guardrail"


def build_local_agent() -> StateGraph:
    """Build the LangGraph StateGraph for the Local Seller Agent."""
    workflow = StateGraph(LocalAgentState)

    workflow.add_node("ingest", ingest)
    workflow.add_node("retrieve_context", retrieve_context)
    workflow.add_node("reason", reason)
    workflow.add_node("guardrail", guardrail)
    workflow.add_node("writeback", writeback)

    workflow.set_entry_point("ingest")
    workflow.add_edge("ingest", "retrieve_context")
    workflow.add_edge("retrieve_context", "reason")
    workflow.add_conditional_edges("reason", should_continue, {
        "reason": "reason",
        "guardrail": "guardrail",
        "writeback": "writeback",
    })
    workflow.add_edge("guardrail", "writeback")
    workflow.add_edge("writeback", END)

    return workflow.compile()


async def run_local_agent(node_id: str, raw_input: str) -> dict[str, Any]:
    """Convenience function to run the Local Seller Agent end-to-end."""
    import time as tmod

    from monitoring.metrics import agent_run_duration, agent_run_total, agent_tokens_used

    start = tmod.time()
    agent = build_local_agent()
    initial = _default_state(node_id, raw_input)
    try:
        result = await agent.ainvoke(initial)
        agent_run_total.labels(agent_type="local", result="success").inc()
        logger.info("Local agent run complete", node_id=node_id, result=result.get("result"))
        return result
    except Exception:
        agent_run_total.labels(agent_type="local", result="failure").inc()
        raise
    finally:
        duration = tmod.time() - start
        agent_run_duration.labels(agent_type="local", trigger_type="api").observe(duration)
        agent_tokens_used.labels(agent_type="local").inc(duration * 10)  # rough estimate: ~10 tok/s
