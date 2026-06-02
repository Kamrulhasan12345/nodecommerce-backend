from sqlalchemy import JSON, Boolean, Column, Float, Integer, String

from .layer1_raw import Base


class CentralFinding(Base):
    __tablename__ = 'central_findings'
    finding_id = Column(String, primary_key=True)
    source_url = Column(String, nullable=False)
    content_summary = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    affected_regions = Column(JSON, nullable=False)
    credibility_score = Column(Float, nullable=False)

class CentralScraperRun(Base):
    __tablename__ = 'central_scraper_runs'
    run_id = Column(String, primary_key=True)
    scraper_type = Column(String, nullable=False)
    items_scraped = Column(Integer, nullable=False)
    items_validated = Column(Integer, nullable=False)

class CentralResearchRun(Base):
    __tablename__ = 'central_research_runs'
    run_id = Column(String, primary_key=True)
    trigger_type = Column(String, nullable=False)
    findings_count = Column(Integer, nullable=False)
    tokens_used = Column(Integer, nullable=False)

class CentralMultiplier(Base):
    __tablename__ = 'central_multipliers'
    district_id = Column(String, primary_key=True)
    product_id = Column(String, primary_key=True)
    horizon_days = Column(Integer, primary_key=True)
    multiplier = Column(Float, nullable=False)
    confidence_tier = Column(String, nullable=False)
    cap_applied = Column(Boolean, nullable=False, default=False)

class CentralSpikeDetection(Base):
    __tablename__ = 'central_spike_detections'
    event_node_id = Column(String, primary_key=True)
    z_score = Column(Float, nullable=False)
    threshold = Column(Float, nullable=False)
    is_spike = Column(Boolean, nullable=False, default=False)

class ForecastRetrigger(Base):
    __tablename__ = 'forecast_retriggers'
    spike_id = Column(String, primary_key=True)
    affected_nodes = Column(JSON, nullable=False)
    affected_products = Column(JSON, nullable=False)
    processed = Column(Boolean, nullable=False, default=False)
