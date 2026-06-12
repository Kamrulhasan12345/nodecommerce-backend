from datetime import datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, Column, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import declarative_base

Base = declarative_base()


class Node(Base):
    __tablename__ = 'nodes'
    node_id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    tier = Column(String, nullable=False)
    node_type = Column(String, nullable=True)
    parent_node_id = Column(String, ForeignKey('nodes.node_id'), nullable=True)
    district_id = Column(String, nullable=True)
    district = Column(String, nullable=True)
    upazila_id = Column(String, nullable=True)
    city = Column(String, nullable=True)
    location = Column(String, nullable=True)
    capacity = Column(Float, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    metadata_ = Column('metadata', JSON, nullable=True)


class Customer(Base):
    __tablename__ = 'customers'
    customer_id = Column(String, primary_key=True)
    upazila_id = Column(String, ForeignKey('nodes.node_id'), nullable=False)
    district_id = Column(String, nullable=False)
    signup_date = Column(DateTime, default=datetime.utcnow, nullable=False)
    status = Column(String, nullable=False, default='active')
    address_raw = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class Product(Base):
    __tablename__ = 'products'
    product_id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    category = Column(String, nullable=True)
    base_price = Column(Float, nullable=False)
    holding_cost = Column(Float, nullable=False)
    description = Column(Text, nullable=True)
    image_url = Column(String, nullable=True)
    seasonality_flag = Column(Boolean, default=False)
    product_type = Column(String, nullable=True)
    base_demand = Column(Float, nullable=True)
    cv_error = Column(Float, default=0.0)


class Transaction(Base):
    __tablename__ = 'transactions'
    txn_id = Column(String, primary_key=True)
    order_type = Column(String, nullable=False)
    from_node_id = Column(String, ForeignKey('nodes.node_id'), nullable=True)
    to_node_id = Column(String, ForeignKey('nodes.node_id'), nullable=True)
    customer_id = Column(String, ForeignKey('customers.customer_id'), nullable=True)
    product_id = Column(String, ForeignKey('products.product_id'), nullable=False)
    quantity = Column(Float, nullable=False)
    unit_price = Column(Float, nullable=False)
    txn_date = Column(DateTime, default=datetime.utcnow, nullable=False)
    is_censored = Column(Boolean, default=False)
    censoring_point = Column(Float, nullable=True)

    __table_args__ = (
        CheckConstraint(
            "(order_type='sale' AND customer_id IS NOT NULL AND from_node_id IS NOT NULL AND to_node_id IS NULL) "
            "OR (order_type='transfer' AND customer_id IS NULL AND from_node_id IS NOT NULL AND to_node_id IS NOT NULL)",
            name='chk_sale_fields'
        ),
    )


class SellerDistrictLink(Base):
    __tablename__ = 'seller_district_links'
    seller_id = Column(String, ForeignKey('nodes.node_id'), primary_key=True)
    district_id = Column(String, ForeignKey('nodes.node_id'), primary_key=True)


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
    stockout_flag = Column(Boolean, default=False)
    sales_rate = Column(Float, default=0.0)
    last_updated = Column(DateTime, default=datetime.utcnow, nullable=False)


class RejectionLog(Base):
    __tablename__ = 'rejection_log'
    node_id = Column(String, ForeignKey('nodes.node_id'), primary_key=True)
    path_id = Column(String, primary_key=True)
    reason_code = Column(String, nullable=False)
    qty_rejected = Column(Float, nullable=False)
