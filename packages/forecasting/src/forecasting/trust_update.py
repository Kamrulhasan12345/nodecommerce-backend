"""Daily trust score update — compares reseller requests vs actual demand.

Reads AgentSignal for yesterday, queries actual transactions,
computes accuracy per reseller, updates ResellerTrust via EMA.
"""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import structlog
from core.db import get_session
from core.models.layer1_raw import Transaction
from core.models.layer2_forecasting import AgentSignal, ResellerTrust
from sqlalchemy import func, select

logger = structlog.get_logger(__name__)

_ALPHA = 0.3
_DEFAULT_TRUST = 0.5
_DEFAULT_WEIGHT = 0.05


async def update_trust_scores(target_date: date | None = None) -> int:
    """Compare yesterday's agent signals to actual demand, update trust scores."""
    yesterday = target_date or date.today() - timedelta(days=1)

    async with get_session() as session:
        signals = await session.execute(
            select(AgentSignal).where(
                AgentSignal.period == yesterday,
                AgentSignal.is_outlier == False,
            )
        )
        signal_list = signals.scalars().all()

        actual_demand = await session.execute(
            select(
                Transaction.from_node_id,
                Transaction.product_id,
                func.sum(Transaction.quantity),
            ).where(
                func.date(Transaction.txn_date) == yesterday,
            ).group_by(Transaction.from_node_id, Transaction.product_id)
        )
        actual_map: dict[tuple[str, str], float] = {}
        for row in actual_demand.all():
            actual_map[(row.from_node_id, row.product_id)] = float(row[2])

    if not signal_list:
        logger.info("trust_update.no_signals", date=yesterday)
        return 0

    updated = 0
    now = datetime.now(UTC)

    async with get_session() as session:
        for sig in signal_list:
            key = (sig.upazila_id, sig.product_id)
            actual = actual_map.get(key, 0.0)

            if actual > 0:
                error = min(abs(sig.requested_qty - actual) / max(actual, 1.0), 1.0)
                accuracy = max(0.0, 1.0 - error)
            else:
                accuracy = 0.5  # neutral when no data

            existing: ResellerTrust | None = await session.get(
                ResellerTrust, sig.reseller_id
            )

            if existing is None:
                # First signal for this reseller — initialise with default
                existing = ResellerTrust(
                    reseller_id=sig.reseller_id,
                    upazila_id=sig.upazila_id,
                    product_id=sig.product_id,
                    trust_score=_DEFAULT_TRUST,
                    weight=_DEFAULT_WEIGHT,
                    signal_count=0,
                    last_accuracy=accuracy,
                    last_requested_qty=sig.requested_qty,
                    last_period=sig.period,
                    last_updated=now,
                )
            else:
                # EMA update
                old_trust = existing.trust_score or _DEFAULT_TRUST
                new_trust = _ALPHA * accuracy + (1 - _ALPHA) * old_trust
                existing.trust_score = round(new_trust, 4)

                # Update weight based on rolling volume share
                existing.signal_count = (existing.signal_count or 0) + 1
                existing.last_accuracy = round(accuracy, 4)
                existing.last_requested_qty = sig.requested_qty
                existing.last_period = sig.period
                existing.last_updated = now

            await session.merge(existing)
            updated += 1

        # Normalize weights within each upazila
        all_trust = await session.execute(select(ResellerTrust))
        upazila_groups: dict[str, list[ResellerTrust]] = {}
        for tr in all_trust.scalars().all():
            upazila_groups.setdefault(tr.upazila_id, []).append(tr)

        for upz, trusts in upazila_groups.items():
            n = len(trusts)
            for tr in trusts:
                tr.weight = round(1.0 / n, 4) if n > 0 else _DEFAULT_WEIGHT
                await session.merge(tr)

    logger.info("trust_update.complete", date=yesterday, updated=updated)
    return updated
