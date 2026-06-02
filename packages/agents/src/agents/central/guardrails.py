"""Central Research Agent guardrails — graduated confidence-based cap."""

import structlog

from agents.config import agent_settings

logger = structlog.get_logger(__name__)


def apply_confidence_cap(multiplier: float, confidence: float) -> tuple[float, str, bool]:
    """Apply graduated confidence-based cap to a central multiplier.
    
    Returns (capped_multiplier, confidence_tier, was_capped).
    """
    if confidence < agent_settings.CENTRAL_AGENT_CONFIDENCE_LOW:
        cap = agent_settings.CENTRAL_AGENT_CAP_LOW
        tier = "low"
    elif confidence < agent_settings.CENTRAL_AGENT_CONFIDENCE_MED:
        cap = agent_settings.CENTRAL_AGENT_CAP_MED
        tier = "medium"
    else:
        cap = agent_settings.CENTRAL_AGENT_CAP_HIGH
        tier = "high"

    was_capped = multiplier > cap
    capped = min(multiplier, cap)

    if was_capped:
        logger.warning("Multiplier capped", original=multiplier, capped=capped, tier=tier, cap=cap)

    return capped, tier, was_capped


def validate_multiplier(multiplier: float) -> bool:
    """Validate that a multiplier is in the acceptable range."""
    return 0.5 <= multiplier <= agent_settings.CENTRAL_AGENT_CAP_HIGH
