"""v3 GraphRAG retrieval — Neo4j subgraph from seller to LLM context."""
import structlog
from knowledge_graph.ekg.query import get_all_active_events as _get_active_events
from knowledge_graph.skg.query import get_knn_nodes, get_seed_node, get_subgraph
from neo4j import Driver

logger = structlog.get_logger(__name__)


class GraphRAGContext:
    def __init__(
        self,
        seed_node: dict | None = None,
        products: list[dict] | None = None,
        intents: list[dict] | None = None,
        signals: list[dict] | None = None,
        neighbor_products: list[dict] | None = None,
        similar_nodes: list[dict] | None = None,
        active_events: list[dict] | None = None,
    ):
        self.seed_node = seed_node or {}
        self.products = products or []
        self.intents = intents or []
        self.signals = signals or []
        self.neighbor_products = neighbor_products or []
        self.similar_nodes = similar_nodes or []
        self.active_events = active_events or []

    def to_llm_context(self, max_tokens: int = 2000) -> str:
        """Compress the subgraph into a token-efficient LLM context string."""
        parts = []

        if self.seed_node:
            parts.append(f"Seller: {self.seed_node.get('name', '?')} ({self.seed_node.get('node_id', '?')})")
            parts.append(f"Location: {self.seed_node.get('upazila_id', '?')}")
            parts.append(f"Type: {self.seed_node.get('tier', '?')}")

        if self.products:
            top = sorted(self.products, key=lambda x: x.get("score", 0), reverse=True)[:10]
            parts.append("Top stocked products (base_velocity):")
            for p in top:
                parts.append(f"  - {p.get('name', p.get('target', {}).get('name', '?'))} (score: {p.get('score', 0):.3f})")

        if self.intents:
            active = [i for i in self.intents if i.get("status") == "active"]
            if active:
                parts.append("Active intents:")
                for i in active[:5]:
                    parts.append(f"  - SKU intent, qty: {i.get('qty', '?')}, valid: {i.get('valid_from', '?')} to {i.get('valid_to', '?')}")

        if self.signals:
            parts.append("Past signals (recent):")
            for s in self.signals[:5]:
                parts.append(f"  - requested_qty: {s.get('requested_qty', '?')}, surplus_qty: {s.get('surplus_qty', '?')}")

        if self.active_events:
            parts.append("Active regional events:")
            for e in self.active_events[:3]:
                parts.append(f"  - {e.get('event_type', '?')} (possibility: {e.get('impact_possibility', '?')}, confidence: {e.get('confidence', '?')})")

        context = "\n".join(parts)
        if len(context) > max_tokens * 4:
            context = context[: max_tokens * 4] + "\n... (truncated)"
        return context


async def retrieve_seller_context(driver: Driver, node_id: str) -> GraphRAGContext:
    """Full GraphRAG retrieval pipeline: seed -> subgraph -> rerank -> compress."""
    seed = await get_seed_node(driver, node_id)

    subgraph = await get_subgraph(driver, node_id, limit=50)
    products = [r for r in subgraph if r.get("type") == "product"]
    intents = [r for r in subgraph if r.get("type") == "intent"]
    signals = [r for r in subgraph if r.get("type") == "signal"]
    neighbor_products = [r for r in subgraph if r.get("type") == "neighbor_product"]

    knn = await get_knn_nodes(driver, node_id, k=5)
    events = await _get_active_events(driver)

    if products:
        products.sort(key=lambda x: x.get("score", 0), reverse=True)
    if signals:
        signals.sort(key=lambda x: x.get("created_at", ""), reverse=True)

    return GraphRAGContext(
        seed_node=seed,
        products=products,
        intents=intents,
        signals=signals,
        neighbor_products=neighbor_products,
        similar_nodes=knn,
        active_events=events,
    )
