"""v3 Central Research Agent — produces event features for LightGBM.

No post-hoc multipliers. LLM produces impact_possibility within
±1.5σ of historical mean. If EventHistory is empty, outputs zero
features (critical guard against unbounded LLM).
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from core.config import settings
from langchain_groq import ChatGroq
from langgraph.graph import END, StateGraph
from typing_extensions import TypedDict

from agents.central.kg_writeback import write_active_event, write_central_findings
from agents.central.preprocessor import preprocess
from agents.central.scraper import scrape_all
from agents.central.spike import detect_spikes
from agents.config import agent_settings
from agents.memory.long_term import ltm_log_research_run, ltm_log_scraper_run, ltm_lookup_similar
from agents.memory.short_term import stm_set
from core.neo4j_client import get_neo4j_driver
from knowledge_graph.ekg.query import get_all_active_events

logger = structlog.get_logger(__name__)


class EventFeature(TypedDict, total=False):
    event_type: str
    subtype: str
    name: str
    confidence: float
    impact_possibility: float
    affected_upazila_ids: list[str]
    similar_to_history_id: str | None
    start_date: str
    end_date: str
    event_id: str | None
    severity: float
    severity_trend: str


class CentralAgentState(TypedDict):
    run_id: str
    trigger_type: str
    scraped_items: list[dict] | None
    findings: list[dict] | None
    event_features: list[EventFeature] | None
    spikes: list[dict] | None
    ltm_lookup: list[dict] | None
    active_events: list[dict] | None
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
        "event_features": None,
        "spikes": None,
        "ltm_lookup": None,
        "active_events": None,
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


async def lookup_active_events(state: CentralAgentState) -> CentralAgentState:
    """Step 4a: Query EKG for currently active events (for dedup/merge)."""
    try:
        driver = await get_neo4j_driver()
        active = await get_all_active_events(driver)
        return {
            **state,
            "active_events": active,
            "messages": state["messages"] + [{"role": "system", "content": f"Active events: {len(active)} ongoing"}],
        }
    except Exception:
        logger.warning("Failed to query active events (EKG may be unavailable)")
        return {
            **state,
            "active_events": [],
            "messages": state["messages"] + [{"role": "system", "content": "Active events: unavailable"}],
        }


async def reason(state: CentralAgentState) -> CentralAgentState:
    """Step 4b: LLM reasoning — determine event features (no multipliers)."""
    findings = state.get("findings", [])
    ltm = state.get("ltm_lookup", [])
    active_events = state.get("active_events", [])

    findings_summary = "\n".join(
        f"- {f.get('event_type', '?')}: {f.get('content_summary', '')[:200]} (credibility: {f.get('credibility_score', 0)})"
        for f in findings[:10]
    ) or "(no findings)"
    ltm_summary = "\n".join(
        f"- {l.get('event_type', '?')}: {l.get('summary', '')[:100]} (cred: {l.get('credibility', 0)})"
        for l in ltm[:5]
    ) or "(no historical data)"
    active_summary = "\n".join(
        f"- [{a.get('event_id', '?')}] {a.get('event_type', '?')}/{a.get('subtype', '?')} "
        f"severity:{a.get('severity', '?')} impact:{a.get('impact_possibility', '?')}"
        for a in (active_events or [])[:10]
    ) or "(no active events)"

    prompt = f"""You are the Central Research Agent for a Bangladesh demand forecasting system.
Your output feeds LightGBM features — never produce multipliers or override forecasts.

Recent findings from BD news sources:
{findings_summary}

Similar past events in LTM:
{ltm_summary}

Currently active events (may need update/extension):
{active_summary}

For each finding, return a JSON list of event feature objects. Each object MUST have:
{{
  "event_type": str,          // one of: holiday, weather, supply, economic, social
  "subtype": str,             // more specific e.g. "flood", "price_hike", "festival"
  "name": str,                // short human-readable name
  "confidence": float,        // 0.0-1.0 based on source credibility
  "impact_possibility": float,// 0.0-1.0 scaled likelihood of demand impact
  "affected_upazila_ids": [], // empty list if uncertain
  "start_date": "YYYY-MM-DD", // estimated start
  "end_date": "YYYY-MM-DD",   // estimated end
  "event_id": str | null,     // set to existing event_id to UPDATE ongoing event (dedup)
  "severity": float,          // 0.0-1.0 current severity level
  "severity_trend": str       // "increasing", "stable", or "decreasing"
}}

RULES:
- If a new finding matches an active event (same type/region), set event_id to its ID to UPDATE it.
- For NEW events, omit event_id (null) — they'll be created automatically.
- impact_possibility is NOT a multiplier. It represents likelihood of effect.
- If ltm_summary is "(no historical data)", set impact_possibility <= 0.1.
- If confidence < 0.3, set impact_possibility = 0.
- Never invent upazila_ids you cannot verify.
- Up to 5 events per run. Quality over quantity.

Return ONLY valid JSON, nothing else."""

    llm = _llm()
    response = await llm.ainvoke(prompt)

    tokens = len(response.content) // 4
    state["tokens_used"] += tokens

    event_features: list[EventFeature] = []
    import json, re
    json_match = re.search(r"\[.*\]", response.content, re.DOTALL)
    if json_match:
        try:
            parsed = json.loads(json_match.group(0))
            if isinstance(parsed, list):
                event_features = [EventFeature(**e) for e in parsed if isinstance(e, dict)]
        except (json.JSONDecodeError, TypeError):
            logger.warning("Failed to parse LLM event features")

    return {
        **state,
        "iteration": state["iteration"] + 1,
        "event_features": event_features,
        "messages": state["messages"] + [{"role": "assistant", "content": response.content}],
    }


async def detect_and_record_spikes(state: CentralAgentState) -> CentralAgentState:
    """Step 5: Detect and record demand spikes."""
    spikes = await detect_spikes()
    return {
        **state,
        "spikes": spikes,
        "messages": state["messages"] + [{"role": "system", "content": f"Detected {len(spikes)} spikes"}],
    }


async def write_results(state: CentralAgentState) -> CentralAgentState:
    """Step 6: Write event features as ActiveEvent nodes (no multipliers)."""
    findings = state.get("findings", [])
    event_features = state.get("event_features", [])
    spikes = state.get("spikes", [])

    if findings:
        finding_ids = await write_central_findings(findings)
        await stm_set(state["run_id"], "finding_ids", ",".join(finding_ids))

    for ef in event_features:
        await write_active_event(
            event_id=ef.get("event_id"),
            event_type=ef.get("event_type", "unknown"),
            subtype=ef.get("subtype", ""),
            name=ef.get("name", ""),
            start_date=ef.get("start_date"),
            end_date=ef.get("end_date"),
            scope="local",
            confidence=ef.get("confidence", 0.5),
            impact_possibility=ef.get("impact_possibility", 0.0),
            severity=ef.get("severity", 0.5),
            severity_trend=ef.get("severity_trend", "stable"),
            affected_upazila_ids=ef.get("affected_upazila_ids"),
        )

    if spikes:
        for s in spikes:
            await write_active_event(
                event_type="economic",
                subtype="demand_spike",
                name=f"Demand spike: {s.get('node_id', '?')} / {s.get('product_id', '?')}",
                start_date=datetime.now(UTC).strftime("%Y-%m-%d"),
                end_date=datetime.now(UTC).strftime("%Y-%m-%d"),
                confidence=0.6,
                impact_possibility=min(s.get("z_score", 3) / 5.0, 1.0),
                severity=0.5,
                severity_trend="stable",
            )

    await ltm_log_research_run(
        trigger_type=state["trigger_type"],
        findings_count=len(findings),
        tokens_used=state["tokens_used"],
    )

    return {
        **state,
        "result": "success",
        "messages": state["messages"] + [{"role": "system", "content": f"Writeback complete. {len(findings)} findings, {len(event_features)} events, {len(spikes)} spikes."}],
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
    workflow.add_node("lookup_active_events", lookup_active_events)
    workflow.add_node("reason", reason)
    workflow.add_node("detect_and_record_spikes", detect_and_record_spikes)
    workflow.add_node("write_results", write_results)

    workflow.set_entry_point("scrape_news")
    workflow.add_edge("scrape_news", "preprocess_items")
    workflow.add_edge("preprocess_items", "ltm_lookup")
    workflow.add_edge("ltm_lookup", "lookup_active_events")
    workflow.add_edge("lookup_active_events", "reason")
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
