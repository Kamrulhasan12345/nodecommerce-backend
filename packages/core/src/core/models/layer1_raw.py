from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, Float, ForeignKey, String
from sqlalchemy.orm import declarative_base

Base = declarative_base()

class Transaction(Base):
    __tablename__ = 'transactions'
    txn_id = Column(String, primary_key=True)
    seller_node_id = Column(String, ForeignKey('nodes.node_id'), nullable=False)
    buyer_node_id = Column(String, ForeignKey('nodes.node_id'), nullable=True)
    product_id = Column(String, ForeignKey('products.product_id'), nullable=False)
    quantity = Column(Float, nullable=False)
    unit_price = Column(Float, nullable=False)
    txn_date = Column(DateTime, default=datetime.utcnow, nullable=False)

class BehavioralEvent(Base):
    __tablename__ = 'behavioral_events'
    event_id = Column(String, primary_key=True)
    user_id = Column(String, nullable=False)
    node_id = Column(String, ForeignKey('nodes.node_id'), nullable=False)
    product_id = Column(String, ForeignKey('products.product_id'), nullable=False)
    action = Column(String, nullable=False)
    event_date = Column(DateTime, default=datetime.utcnow, nullable=False)

class ExternalEvent(Base):
    __tablename__ = 'external_events'
    event_id = Column(String, primary_key=True)
    source_url = Column(String, nullable=True)
    title = Column(String, nullable=False)
    content = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    affected_nodes = Column(JSON, nullable=True)
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)

class Node(Base):
    __tablename__ = 'nodes'
    node_id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    node_type = Column(String, nullable=False)
    city = Column(String, nullable=True)
    district = Column(String, nullable=True)
    location = Column(String, nullable=True) # geometry
    capacity = Column(Float, nullable=True)

class Product(Base):
    __tablename__ = 'products'
    product_id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=True)
    base_price = Column(Float, nullable=False)
    holding_cost = Column(Float, nullable=False)

class DeliveryCost(Base):
    __tablename__ = 'delivery_costs'
    from_node_id = Column(String, ForeignKey('nodes.node_id'), primary_key=True)
    to_node_id = Column(String, ForeignKey('nodes.node_id'), primary_key=True)
    cost_per_unit = Column(Float, nullable=False)
    avg_days = Column(Float, nullable=False)
    distance_km = Column(Float, nullable=False)

class InventoryState(Base):
    __tablename__ = 'inventory_state'
    node_id = Column(String, ForeignKey('nodes.node_id'), primary_key=True)
    product_id = Column(String, ForeignKey('products.product_id'), primary_key=True)
    current_stock = Column(Float, nullable=False)
    last_updated = Column(DateTime, default=datetime.utcnow, nullable=False)

class RejectionLog(Base):
    __tablename__ = 'rejection_log'
    node_id = Column(String, ForeignKey('nodes.node_id'), primary_key=True)
    path_id = Column(String, primary_key=True)
    reason_code = Column(String, nullable=False)
    qty_rejected = Column(Float, nullable=False)
