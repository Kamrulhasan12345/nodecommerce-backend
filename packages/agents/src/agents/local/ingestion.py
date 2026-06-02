"""Parse raw seller input (text/form/voice) into structured SellerRequest."""

import re
import uuid
from datetime import UTC, datetime, timedelta

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)


class ParsedRequest(BaseModel):
    request_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    node_id: str
    raw_input: str
    parsed_sku: str | None = None
    parsed_qty: float | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    confidence: float = 0.0
    source: str = "text"  # text, form, voice


SKU_PATTERNS = [
    re.compile(r"(?:sku|product|item)[:\s]*([A-Za-z0-9\-_]+)", re.IGNORECASE),
    re.compile(r"([A-Za-z]{2,5}-\d{3,})"),
    re.compile(r"(\d{4,})"),
]

QTY_PATTERNS = [
    re.compile(r"(?:qty|quantity|amount|need|want)[:\s]*(\d+)", re.IGNORECASE),
    re.compile(r"(\d+)\s*(?:units?|pcs?|pieces?|kg|boxes?)", re.IGNORECASE),
]

DURATION_PATTERNS = [
    re.compile(r"(?:from|start)[:\s]*(\d{4}-\d{2}-\d{2})", re.IGNORECASE),
    re.compile(r"(?:to|until|end)[:\s]*(\d{4}-\d{2}-\d{2})", re.IGNORECASE),
]


def _extract_sku(text: str) -> tuple[str | None, float]:
    for pat in SKU_PATTERNS:
        m = pat.search(text)
        if m:
            return m.group(1), 0.8
    return None, 0.0


def _extract_qty(text: str) -> tuple[float | None, float]:
    for pat in QTY_PATTERNS:
        m = pat.search(text)
        if m:
            return float(m.group(1)), 0.9
    return None, 0.0


def _extract_dates(text: str) -> tuple[datetime | None, datetime | None]:
    valid_from = None
    valid_to = None
    default_duration = timedelta(days=7)

    for pat in DURATION_PATTERNS:
        m = pat.search(text)
        if m:
            try:
                dt = datetime.strptime(m.group(1), "%Y-%m-%d")
                if "from" in pat.pattern or "start" in pat.pattern:
                    valid_from = dt
                else:
                    valid_to = dt
            except ValueError:
                pass

    if valid_from and not valid_to:
        valid_to = valid_from + default_duration
    if valid_to and not valid_from:
        valid_from = valid_to - default_duration

    return valid_from, valid_to


def parse_seller_request(node_id: str, raw_input: str, source: str = "text") -> ParsedRequest:
    """Parse unstructured seller input into a structured request."""
    logger.info("Parsing seller request", node_id=node_id, source=source, length=len(raw_input))

    sku, sku_conf = _extract_sku(raw_input)
    qty, qty_conf = _extract_qty(raw_input)
    valid_from, valid_to = _extract_dates(raw_input)

    confidence = (sku_conf + qty_conf) / 2.0 if (sku_conf + qty_conf) > 0 else 0.3

    now = datetime.now(UTC)
    return ParsedRequest(
        node_id=node_id,
        raw_input=raw_input,
        parsed_sku=sku,
        parsed_qty=qty,
        valid_from=valid_from or now,
        valid_to=valid_to or (now + timedelta(days=7)),
        confidence=confidence,
        source=source,
    )
