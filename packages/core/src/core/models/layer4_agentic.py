from datetime import datetime

from sqlalchemy import Column, DateTime, Float, Integer, JSON, String

from .layer1_raw import Base


class SellerRequest(Base):
    __tablename__ = 'seller_requests'
    request_id = Column(String, primary_key=True)
    node_id = Column(String, nullable=False)
    raw_input = Column(String, nullable=False)
    parsed_sku = Column(String, nullable=True)
    parsed_qty = Column(Float, nullable=True)
    valid_from = Column(DateTime, nullable=True)
    valid_to = Column(DateTime, nullable=True)

class LocalSignal(Base):
    __tablename__ = 'local_signals'
    signal_id = Column(String, primary_key=True)
    request_id = Column(String, nullable=False)
    upazila_id = Column(String, nullable=False)
    product_id = Column(String, nullable=False)
    guardrail_status = Column(String, nullable=False)
    features = Column(JSON, default=dict)
    n_resellers = Column(Integer, default=0)
    aggregation_date = Column(DateTime, nullable=False)
    period = Column(String, nullable=False)
    logged_at = Column(DateTime, default=datetime.utcnow, nullable=False)

class LocalGuardrailLog(Base):
    __tablename__ = 'local_guardrail_logs'
    signal_id = Column(String, primary_key=True)
    check_type = Column(String, primary_key=True)
    result = Column(String, nullable=False)
    cap_applied = Column(Float, nullable=True)

class HitlEscalation(Base):
    __tablename__ = 'hitl_escalations'
    escalation_id = Column(String, primary_key=True)
    queue_id = Column(String, nullable=False)
    reason_code = Column(String, nullable=False)
    approval_status = Column(String, nullable=False)
    approved_by = Column(String, nullable=True)
    approved_qty = Column(Float, nullable=True)

class FastPathLog(Base):
    __tablename__ = 'fast_path_log'
    queue_id = Column(String, primary_key=True)
    decision = Column(String, nullable=False)
    rationale = Column(String, nullable=False)
    qty_fulfilled = Column(Float, nullable=True)
