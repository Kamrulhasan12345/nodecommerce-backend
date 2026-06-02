from sqlalchemy import JSON, Column, DateTime, Float, String

from .layer1_raw import Base


class KgEmbedding(Base):
    __tablename__ = 'kg_embeddings'
    entity_id = Column(String, primary_key=True)
    entity_type = Column(String, nullable=False)
    embedding = Column(JSON, nullable=False)

class KgNeighborEdge(Base):
    __tablename__ = 'kg_neighbor_edges'
    from_node_id = Column(String, primary_key=True)
    to_node_id = Column(String, primary_key=True)
    distance_km = Column(Float, nullable=False)

class KgAffinityEdge(Base):
    __tablename__ = 'kg_affinity_edges'
    node_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    score = Column(Float, nullable=False)

class KgPastSignal(Base):
    __tablename__ = 'kg_past_signals'
    signal_id = Column(String, primary_key=True)
    node_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    multiplier = Column(Float, nullable=False)
    approved = Column(Float, nullable=False)

class KgSeasonalPattern(Base):
    __tablename__ = 'kg_seasonal_patterns'
    pattern_id = Column(String, primary_key=True)
    node_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    cycle_type = Column(String, nullable=False)
    cycle_value = Column(Float, nullable=False)

class KgIntent(Base):
    __tablename__ = 'kg_intents'
    intent_id = Column(String, primary_key=True)
    node_id = Column(String, nullable=False)
    qty = Column(Float, nullable=False)
    valid_from = Column(DateTime, nullable=False)
    valid_to = Column(DateTime, nullable=False)
    status = Column(String, nullable=False)

class KgEventNode(Base):
    __tablename__ = 'kg_event_nodes'
    event_id = Column(String, primary_key=True)
    event_type = Column(String, nullable=False)
    severity = Column(Float, nullable=False)
    confidence = Column(Float, nullable=False)

class KgRegionCluster(Base):
    __tablename__ = 'kg_region_clusters'
    cluster_id = Column(String, primary_key=True)
    district_id = Column(String, nullable=False)
    upazila_id = Column(String, nullable=False)
    node_id = Column(String, nullable=False)

class KgEventProductLink(Base):
    __tablename__ = 'kg_event_product_links'
    event_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    magnitude = Column(Float, nullable=False)

class KgImpactHistory(Base):
    __tablename__ = 'kg_impact_history'
    history_id = Column(String, primary_key=True)
    event_id = Column(String, nullable=False)
    observed_multiplier = Column(Float, nullable=False)
    p90_lift = Column(Float, nullable=False)
