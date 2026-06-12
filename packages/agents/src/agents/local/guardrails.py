"""Guardrail checks for the Local Seller Agent — v3: feature-based."""

import structlog
from core.config import settings
from core.db import get_session
from core.models.layer4_agentic import LocalGuardrailLog
from core.neo4j_client import get_neo4j_driver
from knowledge_graph.ekg.query import check_macro_collision

from agents.config import agent_settings

logger = structlog.get_logger(__name__)


class GuardrailResult:
    def __init__(self, passed: bool, check_type: str, result: str):
        self.passed = passed
        self.check_type = check_type
        self.result = result


async def check_spam(raw_input: str) -> GuardrailResult:
    """LLM-based spam classification on seller input."""
    from langchain_groq import ChatGroq
    llm = ChatGroq(model=settings.GROQ_MODEL, temperature=0, api_key=settings.GROQ_API_KEY)
    prompt = f"""Classify this seller request as spam or legitimate.
Return ONLY one word: SPAM or LEGITIMATE.

Request: {raw_input[:500]}"""
    response = await llm.ainvoke(prompt)
    is_spam = "SPAM" in response.content.upper()
    return GuardrailResult(
        passed=not is_spam,
        check_type="spam_filter",
        result="spam" if is_spam else "legitimate",
    )


async def check_requested_qty_sanity(requested_qty: float) -> GuardrailResult:
    """Reject zero, negative, or unrealistically large requests."""
    if requested_qty <= 0:
        return GuardrailResult(
            passed=False,
            check_type="requested_qty_sanity",
            result=f"requested_qty={requested_qty} is zero or negative",
        )
    cap = agent_settings.LOCAL_AGENT_MAX_REQUESTED_QTY
    if requested_qty > cap:
        return GuardrailResult(
            passed=False,
            check_type="requested_qty_sanity",
            result=f"requested_qty={requested_qty} exceeds cap={cap}",
        )
    return GuardrailResult(passed=True, check_type="requested_qty_sanity", result="within_cap")


async def check_macro_collision_guardrail(
    upazila_id: str, product_id: str
) -> GuardrailResult:
    """Check EKG for existing high-confidence event coverage."""
    from datetime import datetime, UTC
    driver = await get_neo4j_driver()
    events = await check_macro_collision(driver, upazila_id, product_id, datetime.now(UTC))
    if events:
        max_conf = max(e.get("confidence", 0) for e in events)
        if max_conf > 0.6:
            return GuardrailResult(
                passed=False,
                check_type="macro_collision",
                result=f"high-confidence event exists (confidence={max_conf:.2f})",
            )
    return GuardrailResult(passed=True, check_type="macro_collision", result="no collision")


async def run_all_guardrails(
    raw_input: str,
    requested_qty: float,
    upazila_id: str | None = None,
    product_id: str | None = None,
) -> tuple[bool, list[GuardrailResult]]:
    """Run all guardrail checks. Returns (passed_all, results)."""
    results: list[GuardrailResult] = []

    spam_result = await check_spam(raw_input)
    results.append(spam_result)

    qty_result = await check_requested_qty_sanity(requested_qty)
    results.append(qty_result)

    if upazila_id and product_id:
        collision_result = await check_macro_collision_guardrail(
            upazila_id, product_id
        )
        results.append(collision_result)

    passed_all = all(r.passed for r in results)
    logger.info("Guardrail check complete", passed=passed_all, checks=len(results))
    return passed_all, results


async def log_guardrail_results(request_id: str, results: list[GuardrailResult]) -> None:
    """Persist guardrail results to LocalGuardrailLog."""
    async with get_session() as session:
        for r in results:
            session.add(LocalGuardrailLog(
                signal_id=request_id,
                check_type=r.check_type,
                result=r.result,
            ))
