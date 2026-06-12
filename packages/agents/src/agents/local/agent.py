import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from core.config import settings
from core.db import get_session
from langchain_groq import ChatGroq
from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from core.neo4j_client import get_neo4j_driver
from agents.circuit_breaker import groq_circuit_breaker
from agents.config import agent_settings
from agents.local.graph_rag import retrieve_seller_context
from agents.local.guardrails import log_guardrail_results, run_all_guardrails
from agents.local.ingestion import parse_seller_request
from agents.local.kg_writeback import write_local_signal, write_skg_signal

logger = structlog.get_logger(__name__)

_MAX_RETRIES = 2


class LocalAgentState(TypedDict):
    request_id: str
    node_id: str
    product_id: str | None
    raw_input: str
    parsed: dict[str, Any] | None
    context: str
    requested_qty: float | None
    surplus_qty: float | None
    current_stock: float | None
    sales_rate: float | None
    confidence: str | None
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
        "requested_qty": None,
        "surplus_qty": None,
        "current_stock": None,
        "sales_rate": None,
        "confidence": None,
        "guardrail_status": "pending",
        "rationale": "",
        "iteration": 0,
        "max_iterations": agent_settings.LOCAL_AGENT_MAX_ITERATIONS,
        "messages": [],
        "result": None,
    }


async def ingest(state: LocalAgentState) -> LocalAgentState:
    parsed = parse_seller_request(state["node_id"], state["raw_input"])
    return {
        **state,
        "parsed": parsed.model_dump(),
        "product_id": parsed.parsed_sku,
        "messages": state["messages"] + [{"role": "system", "content": f"Parsed request: SKU={parsed.parsed_sku}, Qty={parsed.parsed_qty}"}],
    }


async def retrieve_context(state: LocalAgentState) -> LocalAgentState:
    driver = await get_neo4j_driver()
    ctx = await retrieve_seller_context(driver, state["node_id"])
    context_str = ctx.to_llm_context()
    return {
        **state,
        "context": context_str,
        "messages": state["messages"] + [{"role": "system", "content": f"Seller context retrieved ({len(context_str)} chars)"}],
    }


async def reason(state: LocalAgentState) -> LocalAgentState:
    llm = _llm()
    prompt = f"""You are a Local Seller Agent in a Bangladesh demand forecasting system.
A seller at node {state['node_id']} has made a request.

Parsed request: {state.get('parsed', {})}
Seller context: {state['context'][:1500]}

Based on the seller's request and context, extract the following features:
1. requested_qty: How much quantity is the seller requesting (float, >= 0)?
2. surplus_qty: How much surplus/extra stock do they have to offer (float, >= 0, default 0)?
3. current_stock: What is their current stock level (float, >= 0)?
4. sales_rate: What is their average daily sales rate (float, >= 0)?
5. confidence: How confident are they in their request? One of: high, medium, low

Respond in this format:
REQUESTED_QTY: <float>
SURPLUS_QTY: <float>
CURRENT_STOCK: <float>
SALES_RATE: <float>
CONFIDENCE: <high|medium|low>
RATIONALE: <text>"""

    for attempt in range(_MAX_RETRIES):
        if not groq_circuit_breaker.is_request_allowed():
            logger.warning("agent.circuit_open")
            break
        try:
            response = await llm.ainvoke(prompt)
            groq_circuit_breaker.record_success()
            content = response.content
            requested_qty = None
            surplus_qty = 0.0
            current_stock = None
            sales_rate = None
            confidence = "medium"
            rationale = ""
            for line in content.split("\n"):
                if line.upper().startswith("REQUESTED_QTY:"):
                    try:
                        requested_qty = float(line.split(":", 1)[1].strip())
                    except ValueError:
                        requested_qty = 0.0
                elif line.upper().startswith("SURPLUS_QTY:"):
                    try:
                        surplus_qty = float(line.split(":", 1)[1].strip())
                    except ValueError:
                        surplus_qty = 0.0
                elif line.upper().startswith("CURRENT_STOCK:"):
                    try:
                        current_stock = float(line.split(":", 1)[1].strip())
                    except ValueError:
                        current_stock = None
                elif line.upper().startswith("SALES_RATE:"):
                    try:
                        sales_rate = float(line.split(":", 1)[1].strip())
                    except ValueError:
                        sales_rate = None
                elif line.upper().startswith("CONFIDENCE:"):
                    val = line.split(":", 1)[1].strip().lower()
                    if val in ("high", "medium", "low"):
                        confidence = val
                elif line.upper().startswith("RATIONALE:"):
                    rationale = line.split(":", 1)[1].strip()
            requested_qty = requested_qty or 0.0
        except Exception:
            groq_circuit_breaker.record_failure()
            if attempt == _MAX_RETRIES - 1:
                logger.warning("agent.llm_failed_all_retries")
                requested_qty = 0.0
                rationale = "LLM unavailable after retries"
            else:
                continue
        break

    return {
        **state,
        "requested_qty": requested_qty,
        "surplus_qty": surplus_qty,
        "current_stock": current_stock,
        "sales_rate": sales_rate,
        "confidence": confidence,
        "rationale": rationale or content[:200] if 'content' in dir() else "",
        "iteration": state["iteration"] + 1,
        "messages": state["messages"] + [{"role": "assistant", "content": f"Extracted: qty={requested_qty}, surplus={surplus_qty}, conf={confidence}"}],
    }


async def guardrail(state: LocalAgentState) -> LocalAgentState:
    requested_qty = state.get("requested_qty") or 0.0
    district_id = None
    if state.get("parsed"):
        district_id = state["parsed"].get("district_id")
    passed_all, results = await run_all_guardrails(
        raw_input=state["raw_input"],
        requested_qty=requested_qty,
        upazila_id=state["node_id"],
        product_id=state.get("product_id"),
    )
    await log_guardrail_results(state["request_id"], results)
    return {
        **state,
        "guardrail_status": "passed" if passed_all else "flagged",
    }


async def writeback(state: LocalAgentState) -> LocalAgentState:
    requested_qty = state.get("requested_qty") or 0.0
    surplus_qty = state.get("surplus_qty") or 0.0
    current_stock = state.get("current_stock")
    sales_rate = state.get("sales_rate")
    confidence = state.get("confidence") or "medium"
    product_id = state.get("product_id") or "unknown"
    rationale = state.get("rationale", "No rationale provided")

    await write_skg_signal(
        node_id=state["node_id"],
        product_id=product_id,
        requested_qty=requested_qty,
        surplus_qty=surplus_qty,
        rationale=rationale,
        approved=True,
    )

    signal_id = await write_local_signal(
        node_id=state["node_id"],
        product_id=product_id,
        request_id=state.get("request_id", ""),
        requested_qty=requested_qty,
        surplus_qty=surplus_qty,
        current_stock=current_stock,
        sales_rate=sales_rate,
        confidence=confidence,
        guardrail_status=state.get("guardrail_status", "passed"),
        rationale=rationale,
    )

    return {
        **state,
        "result": "success",
        "messages": state["messages"] + [{"role": "system", "content": f"Writeback complete. Signal ID: {signal_id}"}],
    }


def should_continue(state: LocalAgentState) -> str:
    if state["iteration"] >= state["max_iterations"]:
        return "writeback"
    if state["requested_qty"] is None:
        return "reason"
    return "guardrail"


def build_local_agent() -> StateGraph:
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
        agent_tokens_used.labels(agent_type="local").inc(duration * 10)
