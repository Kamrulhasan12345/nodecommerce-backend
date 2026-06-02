"""Central Research Agent — LangGraph ReAct loop with dual memory."""

import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from core.config import settings
from langchain_groq import ChatGroq
from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from agents.central.guardrails import apply_confidence_cap
from agents.central.kg_writeback import (
    write_central_findings,
    write_central_multiplier,
    write_ekg_event,
)
from agents.central.preprocessor import preprocess
from agents.central.scraper import scrape_all
from agents.central.spike import detect_spikes, record_spikes
from agents.config import agent_settings
from agents.memory.long_term import ltm_log_research_run, ltm_log_scraper_run, ltm_lookup_similar
from agents.memory.short_term import stm_set

logger = structlog.get_logger(__name__)


class CentralAgentState(TypedDict):
    run_id: str
    trigger_type: str
    scraped_items: list[dict] | None
    findings: list[dict] | None
    multipliers: list[dict] | None
    spikes: list[dict] | None
    ltm_lookup: list[dict] | None
    iteration: int
    max_iterations: int
    messages: list[dict[str, str]]
    tokens_used: int
    result: str | None


def _llm() -> ChatGroq:
    return ChatGroq(model=settings.GROQ_MODEL, temperature=0, api_key=settings.GROQ_API_KEY)


def _default_state(trigger_type: str = "scheduled") -> CentralAgentState:
    return {
        "run_id": str(uuid.uuid4()),
        "trigger_type": trigger_type,
        "scraped_items": None,
        "findings": None,
        "multipliers": None,
        "spikes": None,
        "ltm_lookup": None,
        "iteration": 0,
        "max_iterations": agent_settings.CENTRAL_AGENT_MAX_ITERATIONS,
        "messages": [],
        "tokens_used": 0,
        "result": None,
    }


async def scrape_news(state: CentralAgentState) -> CentralAgentState:
    """Step 1: Scrape BD news sources."""
    items = await scrape_all()
    serialized = [i.model_dump() for i in items]
    await stm_set(state["run_id"], "scraped_count", len(items))

    return {
        **state,
        "scraped_items": serialized,
        "messages": state["messages"] + [{"role": "system", "content": f"Scraped {len(items)} items"}],
    }


async def preprocess_items(state: CentralAgentState) -> CentralAgentState:
    """Step 2: Dedup, validate, filter scraped items."""
    items = state.get("scraped_items", [])
    from agents.central.scraper import ScrapedItem
    parsed = [ScrapedItem(**i) for i in items]
    findings = await preprocess(parsed)

    await ltm_log_scraper_run("all", len(parsed), len(findings))

    return {
        **state,
        "findings": findings,
        "messages": state["messages"] + [{"role": "system", "content": f"Preprocessed: {len(findings)} validated findings"}],
    }


async def ltm_lookup(state: CentralAgentState) -> CentralAgentState:
    """Step 3: Check LTM for similar past events."""
    findings = state.get("findings", [])
    all_lookups: list[dict] = []

    for f in findings[:5]:
        similar = await ltm_lookup_similar(
            f.get("event_type", "unknown"),
            since=datetime.now(UTC),
        )
        all_lookups.extend(similar)

    serialized = [dict(r) for r in all_lookups]

    return {
        **state,
        "ltm_lookup": serialized,
        "messages": state["messages"] + [{"role": "system", "content": f"LTM lookup: {len(serialized)} similar events"}],
    }


async def reason(state: CentralAgentState) -> CentralAgentState:
    """Step 4: LLM reasoning — determine multipliers and event impacts."""
    findings = state.get("findings", [])
    ltm = state.get("ltm_lookup", [])

    findings_summary = "\n".join(
        f"- {f.get('event_type', '?')}: {f.get('content_summary', '')[:200]} (credibility: {f.get('credibility_score', 0)})"
        for f in findings[:10]
    )
    ltm_summary = "\n".join(
        f"- {l.get('event_type', '?')}: {l.get('summary', '')[:100]} (cred: {l.get('credibility', 0)})"
        for l in ltm[:5]
    )

    prompt = f"""You are the Central Research Agent for a Bangladesh demand forecasting system.

Recent findings from BD news sources:
{findings_summary}

Similar past events in LTM:
{ltm_summary}

For each finding, determine:
1. What is the estimated demand impact (multiplier 0.5x to {agent_settings.CENTRAL_AGENT_CAP_HIGH}x)?
2. What confidence tier (low/medium/high) should this have?
3. Which districts might be affected?
4. What products might be affected?

Return a JSON-like analysis for each event."""

    llm = _llm()
    response = await llm.ainvoke(prompt)

    tokens = len(response.content) // 4
    state["tokens_used"] += tokens

    return {
        **state,
        "iteration": state["iteration"] + 1,
        "messages": state["messages"] + [{"role": "assistant", "content": response.content}],
    }


async def detect_and_record_spikes(state: CentralAgentState) -> CentralAgentState:
    """Step 5: Detect and record demand spikes."""
    spikes = await detect_spikes()
    if spikes:
        await record_spikes(spikes)

    return {
        **state,
        "spikes": spikes,
        "messages": state["messages"] + [{"role": "system", "content": f"Detected {len(spikes)} spikes"}],
    }


async def write_results(state: CentralAgentState) -> CentralAgentState:
    """Step 6: Write findings, multipliers, and EKG events."""
    findings = state.get("findings", [])
    spikes = state.get("spikes", [])

    if findings:
        finding_ids = await write_central_findings(findings)
        await stm_set(state["run_id"], "finding_ids", ",".join(finding_ids))

        for f in findings[:5]:
            import re
            district_match = re.search(r"district[:\s]*(\w+)", f.get("content_summary", ""), re.IGNORECASE)
            district_id = district_match.group(1) if district_match else "NATIONAL"

            _, tier, _ = apply_confidence_cap(1.2, f.get("credibility_score", 0.5))

            await write_central_multiplier(
                district_id=district_id,
                product_id="ALL",
                multiplier=1.2,
                horizon=7,
                confidence_tier=tier,
            )

    if spikes:
        for s in spikes:
            await write_ekg_event(
                event_type="demand_spike",
                severity=s.get("z_score", 3) / 5.0,
                confidence=0.6,
                valid_from=datetime.now(UTC),
                valid_to=datetime.now(UTC),
            )

    await ltm_log_research_run(
        trigger_type=state["trigger_type"],
        findings_count=len(findings),
        tokens_used=state["tokens_used"],
    )

    return {
        **state,
        "result": "success",
        "messages": state["messages"] + [{"role": "system", "content": f"Writeback complete. {len(findings)} findings, {len(spikes)} spikes."}],
    }


def should_continue(state: CentralAgentState) -> str:
    if state["iteration"] >= state["max_iterations"]:
        return "write_results"
    if not state.get("spikes"):
        return "detect_and_record_spikes"
    return "write_results"


def build_central_agent() -> StateGraph:
    """Build the LangGraph StateGraph for the Central Research Agent."""
    workflow = StateGraph(CentralAgentState)

    workflow.add_node("scrape_news", scrape_news)
    workflow.add_node("preprocess_items", preprocess_items)
    workflow.add_node("ltm_lookup", ltm_lookup)
    workflow.add_node("reason", reason)
    workflow.add_node("detect_and_record_spikes", detect_and_record_spikes)
    workflow.add_node("write_results", write_results)

    workflow.set_entry_point("scrape_news")
    workflow.add_edge("scrape_news", "preprocess_items")
    workflow.add_edge("preprocess_items", "ltm_lookup")
    workflow.add_edge("ltm_lookup", "reason")
    workflow.add_conditional_edges("reason", should_continue, {
        "detect_and_record_spikes": "detect_and_record_spikes",
        "write_results": "write_results",
    })
    workflow.add_edge("detect_and_record_spikes", "write_results")
    workflow.add_edge("write_results", END)

    return workflow.compile()


async def run_central_agent(trigger_type: str = "scheduled") -> dict[str, Any]:
    """Run the Central Research Agent end-to-end."""
    import time as tmod

    from monitoring.metrics import agent_run_duration, agent_run_total, agent_tokens_used

    start = tmod.time()
    agent = build_central_agent()
    initial = _default_state(trigger_type)
    try:
        result = await agent.ainvoke(initial)
        agent_run_total.labels(agent_type="central", result="success").inc()
        run_result = result.get("result")
        logger.info("Central agent run complete", run_id=result.get("run_id"), result=run_result)
        return result
    except Exception:
        agent_run_total.labels(agent_type="central", result="failure").inc()
        raise
    finally:
        duration = tmod.time() - start
        agent_run_duration.labels(agent_type="central", trigger_type=trigger_type).observe(duration)
        agent_tokens_used.labels(agent_type="central").inc(duration * 10)
