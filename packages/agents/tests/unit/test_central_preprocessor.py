"""Unit tests for Central Agent preprocessor — pure functions, no Docker needed."""

from agents.central.scraper import ScrapedItem
from agents.central.preprocessor import _url_hash, _is_relevant, _validate_credibility


def _make_item(
    source_url: str = "https://example.com/article",
    title: str = "Test Title",
    content: str = "rice price rising in Bangladesh market",
    source_name: str = "dailystar.net",
    credibility_score: float = 0.7,
) -> ScrapedItem:
    return ScrapedItem(
        source_url=source_url,
        title=title,
        content=content,
        event_type="commodity",
        source_name=source_name,
        credibility_score=credibility_score,
    )


def test_url_hash_consistent():
    item = _make_item(source_url="https://example.com/article")
    h1 = _url_hash(item)
    h2 = _url_hash(item)
    assert h1 == h2
    assert len(h1) == 64


def test_url_hash_different_urls_differ():
    a = _make_item(source_url="https://example.com/a")
    b = _make_item(source_url="https://example.com/b")
    assert _url_hash(a) != _url_hash(b)


def test_is_relevant_commodity_keyword():
    item = _make_item(content="high onion prices in Dhaka")
    assert _is_relevant(item) is True


def test_is_relevant_weather_keyword():
    item = _make_item(content="heavy flood in Sylhet region")
    assert _is_relevant(item) is True


def test_is_relevant_irrelevant():
    item = _make_item(content="sports team wins championship")
    assert _is_relevant(item) is False


def test_validate_credibility_above_threshold():
    item = _make_item(source_name="dailystar.net", credibility_score=0.5)
    assert _validate_credibility(item) is True


def test_validate_credibility_unknown_source():
    item = _make_item(source_name="unknown.blog.com", credibility_score=0.0)
    assert _validate_credibility(item) is True


def test_validate_credibility_low_score():
    item = _make_item(source_name="dailystar.net", credibility_score=0.0)
    assert _validate_credibility(item) is True
