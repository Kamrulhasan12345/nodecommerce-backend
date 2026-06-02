from sqlalchemy import JSON, Column, DateTime, Float, Integer, String

from .layer1_raw import Base


class FulfillmentQueue(Base):
    __tablename__ = 'fulfillment_queue'
    queue_id = Column(String, primary_key=True)
    source_type = Column(String, nullable=False)
    node_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    qty_required = Column(Float, nullable=False)
    status = Column(String, nullable=False)
    priority = Column(Integer, nullable=False)

class InventoryReservation(Base):
    __tablename__ = 'inventory_reservations'
    reservation_id = Column(String, primary_key=True)
    queue_id = Column(String, nullable=False)
    qty = Column(Float, nullable=False)
    reserved_until = Column(DateTime, nullable=False)
    status = Column(String, nullable=False)

class NodeReliability(Base):
    __tablename__ = 'node_reliability'
    node_id = Column(String, primary_key=True)
    reliability_score = Column(Float, nullable=False)
    rejection_rate_30d = Column(Float, nullable=False)
    fulfillment_rate_30d = Column(Float, nullable=False)

class PheromoneTrail(Base):
    __tablename__ = 'pheromone_trails'
    from_node_id = Column(String, primary_key=True)
    to_node_id = Column(String, primary_key=True)
    trail_strength = Column(Float, nullable=False)

class AcoRun(Base):
    __tablename__ = 'aco_runs'
    run_id = Column(String, primary_key=True)
    trigger_type = Column(String, nullable=False)
    params = Column(JSON, nullable=False)

class AcoPath(Base):
    __tablename__ = 'aco_paths'
    path_id = Column(String, primary_key=True)
    run_id = Column(String, nullable=False)
    nodes_ordered = Column(JSON, nullable=False)
    total_cost = Column(Float, nullable=False)
    rank = Column(Integer, nullable=False)

class AcoExecution(Base):
    __tablename__ = 'aco_execution'
    exec_id = Column(String, primary_key=True)
    path_id = Column(String, nullable=False)
    node_id = Column(String, nullable=False)
    qty_assigned = Column(Float, nullable=False)
    status = Column(String, nullable=False)
    offered_at = Column(DateTime, nullable=False)
    responded_at = Column(DateTime, nullable=True)

class MarginSettlement(Base):
    __tablename__ = 'margin_settlements'
    exec_id = Column(String, primary_key=True)
    node_id = Column(String, primary_key=True)
    amount_bdt = Column(Float, nullable=False)
    share_pct = Column(Float, nullable=False)
    status = Column(String, nullable=False)

class DeliveryManifest(Base):
    __tablename__ = 'delivery_manifests'
    exec_id = Column(String, primary_key=True)
    from_node_id = Column(String, nullable=False)
    to_node_id = Column(String, nullable=False)
    qty = Column(Float, nullable=False)
    tracking_number = Column(String, nullable=True)
    status = Column(String, nullable=False)

class NodeFulfillmentRate(Base):
    __tablename__ = 'node_fulfillment_rates'
    node_id = Column(String, primary_key=True)
    rate_30d = Column(Float, nullable=False)
