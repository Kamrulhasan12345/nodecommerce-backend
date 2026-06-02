"""Tests for the Central Research Agent preprocessor."""

import pytest
from agents.central.scraper import ScrapedItem
from agents.central.preprocessor import _url_hash, _is_relevant, _validate_credibility


def test_url_hash_consistency():
    h1 = _url_hash(ScrapedItem(source_url="https://example.com", title="test", content="test", event_type="economic", source_name="bbs.gov.bd"))
    h2 = _url_hash(ScrapedItem(source_url="https://example.com", title="test", content="test", event_type="economic", source_name="bbs.gov.bd"))
    assert h1 == h2


def test_url_hash_different():
    h1 = _url_hash(ScrapedItem(source_url="https://example.com/a", title="test", content="test", event_type="economic", source_name="bbs.gov.bd"))
    h2 = _url_hash(ScrapedItem(source_url="https://example.com/b", title="test", content="test", event_type="economic", source_name="bbs.gov.bd"))
    assert h1 != h2


def test_is_relevant_with_commodity():
    item = ScrapedItem(source_url="https://example.com", title="test", content="commodity prices rising in Bangladesh", event_type="economic", source_name="bbs.gov.bd")
    assert _is_relevant(item) is True


def test_is_relevant_with_demand():
    item = ScrapedItem(source_url="https://example.com", title="test", content="increased demand for rice this season", event_type="economic", source_name="bbs.gov.bd")
    assert _is_relevant(item) is True


def test_is_relevant_with_flood():
    item = ScrapedItem(source_url="https://example.com", title="flood in Sylhet region", content="flood damage to crops", event_type="weather", source_name="bmd.gov.bd")
    assert _is_relevant(item) is True


def test_is_relevant_irrelevant():
    item = ScrapedItem(source_url="https://example.com", title="sports news", content="football match results today", event_type="sports", source_name="dailystar.net")
    assert _is_relevant(item) is False


def test_validate_credibility_bbs():
    item = ScrapedItem(source_url="https://bbs.gov.bd/data", title="test", content="economic data", event_type="economic", source_name="bbs.gov.bd", credibility_score=0.9)
    assert _validate_credibility(item) is True


def test_validate_credibility_low_score():
    item = ScrapedItem(source_url="https://bbs.gov.bd/data", title="test", content="economic data", event_type="economic", source_name="bbs.gov.bd", credibility_score=0.0)
    assert _validate_credibility(item) is True


def test_validate_credibility_unknown_source():
    item = ScrapedItem(source_url="https://unknown.com", title="test", content="test", event_type="economic", source_name="unknown.com", credibility_score=0.0)
    assert _validate_credibility(item) is True
