"""Guardrail checks for the Local Seller Agent."""

import statistics
from datetime import UTC, datetime

import structlog
from core.config import settings
from core.db import get_session
from core.models.layer4_agentic import LocalGuardrailLog
from core.neo4j_client import get_neo4j_driver
from knowledge_graph.ekg.query import check_macro_collision

from agents.config import agent_settings

logger = structlog.get_logger(__name__)


class GuardrailResult:
    def __init__(self, passed: bool, check_type: str, result: str, cap_applied: float | None = None):
        self.passed = passed
        self.check_type = check_type
        self.result = result
        self.cap_applied = cap_applied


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
        cap_applied=0.0 if is_spam else None,
    )


async def check_outlier(proposed_multiplier: float, past_signals: list[float]) -> GuardrailResult:
    """Z-score outlier check against historical signals."""
    if len(past_signals) < 3:
        return GuardrailResult(passed=True, check_type="outlier_check", result="insufficient_history")

    mean = statistics.mean(past_signals)
    stdev = statistics.stdev(past_signals) if len(past_signals) > 1 else 1.0
    if stdev == 0:
        stdev = 0.1

    z = (proposed_multiplier - mean) / stdev
    threshold = agent_settings.OUTLIER_Z_SCORE_THRESHOLD

    if abs(z) > threshold:
        return GuardrailResult(
            passed=False,
            check_type="outlier_check",
            result=f"z_score={z:.2f} exceeds threshold={threshold}",
            cap_applied=min(max(proposed_multiplier, 0.5), agent_settings.LOCAL_AGENT_MULTIPLIER_CAP),
        )
    return GuardrailResult(passed=True, check_type="outlier_check", result=f"z_score={z:.2f} within threshold")


async def check_cap(proposed_multiplier: float) -> GuardrailResult:
    """Cap multiplier within allowed range."""
    max_cap = agent_settings.LOCAL_AGENT_MULTIPLIER_CAP
    if proposed_multiplier > max_cap:
        return GuardrailResult(
            passed=False,
            check_type="cap_check",
            result=f"multiplier={proposed_multiplier} exceeds cap={max_cap}",
            cap_applied=max_cap,
        )
    return GuardrailResult(passed=True, check_type="cap_check", result="within_cap")


async def check_macro_collision_guardrail(
    district_id: str, product_id: str, signal_date: datetime
) -> GuardrailResult:
    """Check EKG for existing high-confidence event coverage."""
    driver = await get_neo4j_driver()
    events = await check_macro_collision(driver, district_id, product_id, signal_date)

    if events:
        max_conf = max(e.get("confidence", 0) for e in events)
        if max_conf > 0.6:
            return GuardrailResult(
                passed=False,
                check_type="macro_collision",
                result=f"high-confidence event exists (confidence={max_conf:.2f})",
                cap_applied=1.0,
            )
    return GuardrailResult(passed=True, check_type="macro_collision", result="no collision")


async def run_all_guardrails(
    raw_input: str,
    proposed_multiplier: float,
    past_signals: list[float],
    district_id: str | None = None,
    product_id: str | None = None,
    signal_date: datetime | None = None,
) -> tuple[bool, list[GuardrailResult]]:
    """Run all guardrail checks. Returns (passed_all, results)."""
    results: list[GuardrailResult] = []

    spam_result = await check_spam(raw_input)
    results.append(spam_result)

    outlier_result = await check_outlier(proposed_multiplier, past_signals)
    results.append(outlier_result)

    cap_result = await check_cap(proposed_multiplier)
    results.append(cap_result)

    if district_id and product_id:
        collision_result = await check_macro_collision_guardrail(
            district_id, product_id, signal_date or datetime.now(UTC)
        )
        results.append(collision_result)

    passed_all = all(r.passed for r in results)
    logger.info("Guardrail check complete", passed=passed_all, checks=len(results))
    return passed_all, results


async def log_guardrail_results(signal_id: str, results: list[GuardrailResult]) -> None:
    """Persist guardrail results to LocalGuardrailLog."""
    async with get_session() as session:
        for r in results:
            session.add(LocalGuardrailLog(
                signal_id=signal_id,
                check_type=r.check_type,
                result=r.result,
                cap_applied=r.cap_applied,
            ))
