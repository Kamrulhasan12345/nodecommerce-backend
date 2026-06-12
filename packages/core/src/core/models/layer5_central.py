from datetime import UTC, datetime

from sqlalchemy import Column, DateTime, Float, Integer, JSON, String, func

from .layer1_raw import Base


class CentralFinding(Base):
    __tablename__ = 'central_findings'
    finding_id = Column(String, primary_key=True)
    source_url = Column(String, nullable=False)
    content_summary = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    subtype = Column(String, nullable=True)
    affected_regions = Column(JSON, nullable=False)
    credibility_score = Column(Float, nullable=False)
    extracted_at = Column(DateTime(timezone=True), nullable=False, default=datetime.now(UTC))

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
