"""v3 Event feature generator — EKG ActiveEvents + EventHistory → typed feature columns.

Flow:
  1. Hardcoded BD holiday features (deterministic dates, effects bounded by EventHistory).
  2. EKG ActiveEvents with HistoricalEvent references → typed f_* columns.
  3. Fallback to Postgres CentralFinding if EKG is unavailable.

All 5 event types (holiday, weather, supply, economic, social) get 6 columns each:
effect, lead_lag, weeks_to_start, weeks_since_end, uncertainty, impact_poss.

Calendar features (f_cal_*) are computed in calendar.py — this only handles events.
"""

import datetime
from typing import Any

import structlog
from core.db import get_session
from core.models.layer2_forecasting import FeatureStore
from core.models.layer5_central import CentralFinding
from core.neo4j_client import get_neo4j_driver
from knowledge_graph.ekg.query import get_active_events_with_history, get_all_active_events, get_affected_upazilas, get_event_history_stats
from sqlalchemy import select

logger = structlog.get_logger()

# ── Hardcoded BD holiday dates (2024-2026) ──────────────────────────
# In production, use hijridate or an API; these are sufficient for dev/CI.

_HOLIDAYS: dict[str, list[datetime.date]] = {
    "ramadan": [
        datetime.date(2024, 3, 11),
        datetime.date(2025, 3, 1),
        datetime.date(2026, 2, 18),
    ],
    "eid_fitr": [
        datetime.date(2024, 4, 11),
        datetime.date(2025, 3, 31),
        datetime.date(2026, 3, 20),
    ],
    "eid_adha": [
        datetime.date(2024, 6, 17),
        datetime.date(2025, 6, 6),
        datetime.date(2026, 5, 27),
    ],
    "pahela_baishakh": [
        datetime.date(2024, 4, 14),
        datetime.date(2025, 4, 14),
        datetime.date(2026, 4, 14),
    ],
}

_HOLIDAY_EFFECTS: dict[str, float] = {
    "ramadan": 0.15,
    "eid_fitr": 0.25,
    "eid_adha": 0.30,
    "pahela_baishakh": 0.10,
}

_HOLIDAY_UNCERTAINTY: dict[str, float] = {
    "ramadan": 0.10,
    "eid_fitr": 0.15,
    "eid_adha": 0.20,
    "pahela_baishakh": 0.08,
}

_EVENT_TYPE_TO_PREFIX = {
    "holiday": "f_holiday",
    "weather": "f_weather",
    "supply": "f_supply_disruption",
    "economic": "f_economic",
    "social": "f_social",
}

_DEFAULT_EFFECT = 0.1
_DEFAULT_UNCERTAINTY = 0.1


def _compute_holiday_features(period: datetime.date) -> dict[str, float]:
    """Compute hardcoded holiday features for a given date.

    Returns a flat dict keyed by column name (e.g. f_holiday_eid_adha_effect).
    """
    features: dict[str, float] = {}

    for subtype, dates in _HOLIDAYS.items():
        prefix = f"f_holiday_{subtype}"

        effect = 0.0
        lead_lag = 0.0
        weeks_to_start = 0
        weeks_since_end = 0
        uncertainty = 0.0
        impact_poss = 0.0

        for holiday_date in dates:
            if subtype == "ramadan":
                window_start = holiday_date
                window_end = holiday_date + datetime.timedelta(days=29)
            else:
                window_start = holiday_date - datetime.timedelta(days=2)
                window_end = holiday_date + datetime.timedelta(days=2)

            days_diff = (period - holiday_date).days

            if window_start <= period <= window_end:
                effect = _HOLIDAY_EFFECTS[subtype]
                uncertainty = _HOLIDAY_UNCERTAINTY[subtype]
                impact_poss = 0.8
                if subtype == "ramadan":
                    lead_lag = (period - holiday_date).days / 29.0
                else:
                    lead_lag = (period - holiday_date).days / 3.0
                weeks_to_start = 0
                weeks_since_end = 0
                break
            elif period < window_start:
                days_until = (window_start - period).days
                weeks_to_start = max(0, days_until // 7)
                if weeks_to_start <= 4:
                    proximity = 1.0 - (days_until / (4 * 7))
                    effect = _HOLIDAY_EFFECTS[subtype] * proximity * 0.5
                    uncertainty = _HOLIDAY_UNCERTAINTY[subtype] * (1.0 - proximity * 0.5)
                    impact_poss = max(0.3, 0.8 * proximity)
                weeks_since_end = 0
                break
            elif period > window_end:
                days_since = (period - window_end).days
                weeks_since_end = days_since // 7
                if weeks_since_end <= 2:
                    decay = max(0.0, 1.0 - weeks_since_end / 2.0)
                    effect = _HOLIDAY_EFFECTS[subtype] * decay * 0.3
                    uncertainty = _HOLIDAY_UNCERTAINTY[subtype]
                    impact_poss = 0.3 * decay
                weeks_to_start = 0

        features[f"{prefix}_effect"] = round(effect, 4)
        features[f"{prefix}_lead_lag"] = round(lead_lag, 4)
        features[f"{prefix}_weeks_to_start"] = float(weeks_to_start)
        features[f"{prefix}_weeks_since_end"] = float(weeks_since_end)
        features[f"{prefix}_uncertainty"] = round(uncertainty, 4)
        features[f"{prefix}_impact_poss"] = round(impact_poss, 4)

    return features


async def _fetch_ekg_events(period: datetime.date) -> dict[str, dict[str, Any]]:
    """Query EKG ActiveEvents + HistoricalEvent stats.

    Returns event_map: {column_key: {effect, confidence, count}}
    Falls back to Postgres CentralFinding if EKG unavailable.
    """
    try:
        driver = await get_neo4j_driver()
    except Exception:
        logger.warning("event_features.neo4j_unavailable")
        return await _fetch_central_findings(period)

    try:
        events = await get_all_active_events(driver)
        event_map: dict[str, dict[str, Any]] = {}

        for ev in events:
            event_type = ev.get("event_type", "")
            subtype = ev.get("subtype", "") or ""
            prefix = _EVENT_TYPE_TO_PREFIX.get(event_type, "f_holiday")
            key = f"{prefix}_{subtype}" if subtype else prefix

            impact_poss = ev.get("impact_possibility", 0.0) or 0.0

            stats = await get_event_history_stats(driver, event_type)
            hist_mean = stats.get("effect_mean", 0.0) or 0.0
            hist_std = stats.get("effect_std", 0.0) or _DEFAULT_UNCERTAINTY
            n_obs = stats.get("n_obs", 0) or 0

            if n_obs > 0:
                effect = impact_poss * max(hist_mean, _DEFAULT_EFFECT)
                uncertainty = max(hist_std, _DEFAULT_UNCERTAINTY)
            else:
                effect = impact_poss * _DEFAULT_EFFECT
                uncertainty = _DEFAULT_UNCERTAINTY

            if key not in event_map:
                event_map[key] = {"effect": 0.0, "confidence": 0.0, "count": 0}
            event_map[key]["effect"] = min(event_map[key]["effect"] + effect, 2.0)
            event_map[key]["confidence"] = max(event_map[key]["confidence"], impact_poss)
            event_map[key]["count"] += 1

        return event_map
    except Exception:
        logger.warning("event_features.ekg_query_failed", exc_info=True)
        return await _fetch_central_findings(period)
    finally:
        try:
            await driver.close()
        except Exception:
            pass


async def _fetch_central_findings(period: datetime.date) -> dict[str, dict[str, Any]]:
    """Fallback: read CentralFinding from Postgres (pre-v3 behavior)."""
    async with get_session() as session:
        findings_result = await session.execute(
            select(CentralFinding).where(CentralFinding.extracted_at >= period - datetime.timedelta(days=90))
        )
        findings = findings_result.scalars().all()

    event_map: dict[str, dict[str, Any]] = {}
    for f in findings:
        prefix = _EVENT_TYPE_TO_PREFIX.get(f.event_type, "f_holiday")
        key = f"{prefix}_{f.subtype}" if f.subtype else prefix
        if key not in event_map:
            event_map[key] = {"effect": 0.0, "confidence": 0.0, "count": 0}
        event_map[key]["effect"] += (f.credibility_score or 0.5) * 0.1
        event_map[key]["confidence"] = max(event_map[key]["confidence"], f.credibility_score or 0)
        event_map[key]["count"] += 1

    return event_map


async def compute_event_features(target_date: datetime.date | None = None) -> int:
    """Compute event features for all upazilas.

    1. Hardcoded BD holiday features (effect, lead_lag, weeks_to_start, etc.)
    2. EKG ActiveEvents with HistoricalEvent bounds → typed feature overrides
    3. Falls back to Postgres CentralFinding if EKG unavailable
    """
    period = target_date or datetime.date.today()
    written = 0

    holiday_features = _compute_holiday_features(period)
    event_map = await _fetch_ekg_events(period)

    async with get_session() as session:
        upazila_result = await session.execute(
            select(FeatureStore.upazila_id.distinct())
        )
        upazila_ids = [r[0] for r in upazila_result.all()]

        if not upazila_ids:
            return 0

        pairs_result = await session.execute(
            select(FeatureStore.upazila_id, FeatureStore.product_id)
            .where(FeatureStore.period == period)
        )
        upazila_product_pairs: set[tuple[str, str]] = set()
        for r in pairs_result.all():
            upazila_product_pairs.add((r[0], r[1]))

        if not upazila_product_pairs:
            for upazila_id in upazila_ids:
                upazila_product_pairs.add((upazila_id, "UNKNOWN"))

        for upazila_id, product_id in upazila_product_pairs:
            existing = await session.get(FeatureStore, (upazila_id, product_id, period))
            if existing is None:
                continue

            # Apply hardcoded holiday features
            for col_name, val in holiday_features.items():
                if hasattr(existing, col_name):
                    setattr(existing, col_name, val)

            # Apply EKG / CentralFinding event overrides
            for key, val in event_map.items():
                effect_col = f"{key}_effect" if not key.endswith("_effect") else key
                impact_poss_col = f"{key.split('_effect')[0]}_impact_poss"

                if hasattr(existing, effect_col):
                    existing_val = getattr(existing, effect_col, 0.0) or 0.0
                    setattr(existing, effect_col, min(existing_val + val["effect"], 2.0))
                if hasattr(existing, impact_poss_col):
                    setattr(existing, impact_poss_col, max(
                        getattr(existing, impact_poss_col, 0.0) or 0.0,
                        val["confidence"],
                    ))

            await session.merge(existing)
            written += 1

    logger.info(
        "event_features.computed",
        upazilas=len(upazila_ids),
        holiday_cols=len(holiday_features),
        ekg_events=len(event_map),
        written=written,
    )
    return written
