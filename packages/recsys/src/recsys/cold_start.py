"""Cold-start fallback strategies for new nodes and products."""
import pandas as pd
import structlog

logger = structlog.get_logger()

DEFAULT_AFFINITY = 0.1


def cold_start_fallback(
    known_scores: pd.DataFrame,
    new_node_ids: list[str] | None = None,
    new_product_ids: list[str] | None = None,
) -> pd.DataFrame:
    rows: list[dict] = []
    if new_node_ids and new_product_ids:
        for nid in new_node_ids:
            for pid in new_product_ids:
                rows.append({
                    "node_id": nid,
                    "product_id": pid,
                    "affinity_score": DEFAULT_AFFINITY,
                })
    if new_node_ids and not new_product_ids and not known_scores.empty:
        products = known_scores["product_id"].unique()
        for nid in new_node_ids:
            for pid in products:
                rows.append({
                    "node_id": nid,
                    "product_id": pid,
                    "affinity_score": DEFAULT_AFFINITY,
                })
    if rows:
        logger.info("cold_start_fallback", count=len(rows))
    return pd.DataFrame(rows)
