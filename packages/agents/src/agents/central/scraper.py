"""Async scrapers for BD news and data sources.

Daily Star — RSS feeds (business, economy, frontpage)
Prothom Alo English — REST API (www.en.prothomalo.com/api/v1/advanced-search)
BMD — Weather forecast API (api.bdservers.site)
BBS — Removed (PDF-only, not scrapable)
"""
from __future__ import annotations

import asyncio
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

import httpx
import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger(__name__)

COMMODITY_KEYWORDS = [
    "price", "commodity", "demand", "supply", "shortage", "surplus",
    "harvest", "flood", "drought", "cyclone", "import", "export",
    "market", "inflation", "subsidy", "crop", "onion", "rice",
    "vegetable", "fuel", "gas", "petrol", "oil",
]


class ScrapedItem(BaseModel):
    source_url: str
    title: str
    content: str
    event_type: str
    source_name: str
    scraped_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    credibility_score: float = 0.5


def _score_source(source: str) -> float:
    scores = {
        "bmd.gov.bd": 0.85,
        "dailystar.net": 0.70,
        "prothomalo.com": 0.65,
    }
    for domain, score in scores.items():
        if domain in source:
            return score
    return 0.5


def _is_relevant(text: str, title: str = "") -> bool:
    combined = (text + " " + title).lower()
    return any(kw in combined for kw in COMMODITY_KEYWORDS)


# ── Daily Star (RSS) ──────────────────────────────────────────────────────────

DAILY_STAR_RSS_FEEDS = [
    ("https://www.thedailystar.net/business/rss.xml", "commodity"),
    ("https://www.thedailystar.net/business/economy/rss.xml", "commodity"),
    ("https://www.thedailystar.net/frontpage/rss.xml", "general"),
]


async def _scrape_dailystar(client: httpx.AsyncClient) -> list[ScrapedItem]:
    items: list[ScrapedItem] = []
    seen_links: set[str] = set()
    for url, event_type in DAILY_STAR_RSS_FEEDS:
        try:
            response = await client.get(url, timeout=15, follow_redirects=True)
            response.raise_for_status()
        except Exception as e:
            logger.warning("DailyStar RSS failed", url=url, error=str(e))
            continue

        try:
            root = ET.fromstring(response.text)
        except ET.ParseError as e:
            logger.warning("DailyStar RSS parse error", url=url, error=str(e))
            continue

        for entry in root.findall(".//item"):
            title_el = entry.find("title")
            title_raw = ET.tostring(title_el, encoding="unicode") if title_el is not None else ""
            title = re.sub(r"<[^>]+>", " ", title_raw).strip()
            desc_raw = entry.findtext("description") or ""
            desc = re.sub(r"<[^>]+>", " ", desc_raw)
            desc = re.sub(r"\s+", " ", desc).strip()
            link = (entry.findtext("link") or "").strip()

            content = f"{title}\n\n{desc}" if title and desc else (title or desc)

            if not _is_relevant(content):
                continue

            if link in seen_links:
                continue
            seen_links.add(link)

            items.append(ScrapedItem(
                source_url=link or url,
                title=title or "Daily Star — Business",
                content=desc or title,
                event_type=event_type,
                source_name="dailystar.net",
                credibility_score=_score_source("dailystar.net"),
            ))

    logger.info("DailyStar scrape complete", items=len(items))
    return items


# ── Prothom Alo English (API) ─────────────────────────────────────────────────

PROTHOM_ALO_API = "https://en.prothomalo.com/api/v1/advanced-search"

PROTHOM_ALO_SEARCH_TERMS = [
    "rice", "onion", "commodity", "inflation",
    "price hike", "vegetable", "fuel",
]


async def _scrape_prothomalo(client: httpx.AsyncClient) -> list[ScrapedItem]:
    items: list[ScrapedItem] = []
    seen_ids: set[str] = set()
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    week_ago_ms = now_ms - 7 * 24 * 60 * 60 * 1000

    for term in PROTHOM_ALO_SEARCH_TERMS:
        url = (
            f"{PROTHOM_ALO_API}"
            f"?q={term}"
            f"&fields=headline,tags,published-at,cards"
            f"&offset=0&limit=10"
            f"&sort=latest-published"
            f"&published-after={week_ago_ms}"
            f"&published-before={now_ms}"
        )

        try:
            response = await client.get(url, timeout=15)
            response.raise_for_status()
            data = response.json()
        except Exception as e:
            logger.warning("ProthomAlo API failed", term=term, error=str(e))
            continue

        for article in data.get("items", []):
            article_id = str(article.get("id", ""))
            if article_id in seen_ids:
                continue
            seen_ids.add(article_id)

            headline = article.get("headline", "").strip()
            if not headline:
                continue

            content_parts: list[str] = []
            for card in article.get("cards", []):
                for el in card.get("story-elements", []):
                    if el.get("type") == "text":
                        clean = re.sub(r"<[^>]+>", "", el.get("text", ""))
                        clean = re.sub(r"\s+", " ", clean).strip()
                        if clean:
                            content_parts.append(clean)

            full_text = " ".join(content_parts)

            source_url = article.get("url", "") or ""
            if not source_url and article_id:
                slug = re.sub(r"[^a-z0-9-]", "", headline.lower().replace(" ", "-"))[:80]
                source_url = f"https://en.prothomalo.com/article/{article_id}/{slug}"

            combined = f"{headline} {full_text}"
            if not _is_relevant(combined):
                continue

            items.append(ScrapedItem(
                source_url=source_url,
                title=headline,
                content=full_text[:2000],
                event_type="commodity",
                source_name="prothomalo.com",
                credibility_score=_score_source("prothomalo.com"),
            ))

    logger.info("ProthomAlo scrape complete", search_terms=len(PROTHOM_ALO_SEARCH_TERMS), items=len(items))
    return items


# ── BMD Weather Forecast API ──────────────────────────────────────────────────

BMD_API = "https://api.bdservers.site/upazila_forecast_steps_recent"

# One upazila per division to check for extreme weather
# (lat, lon) pairs included for optional dynamic PCODE resolution
BMD_SAMPLE_PCODES = [
    ("202224", "Cox's Bazar Sadar", "Chittagong", 21.43, 91.98),
    ("302640", "Dhaka", "Dhaka", 23.81, 90.41),
    ("456152", "Mymensingh Sadar", "Mymensingh", 24.75, 90.41),
    ("508878", "Sirajganj Sadar", "Rajshahi", 24.46, 89.71),
    ("558549", "Rangpur Sadar", "Rangpur", 25.75, 89.25),
    ("507655", "Pabna Sadar", "Khulna", 24.00, 89.24),
    ("309395", "Tangail Sadar", "Dhaka", 24.25, 89.92),
    ("305454", "Madaripur Sadar", "Barisal", 23.17, 90.21),
    ("503083", "Sylhet Sadar", "Sylhet", 24.90, 91.87),
]

EXTREME_THRESHOLDS = {
    "rf": {"val_avg": 20.0},           # mm per 3h — heavy rain (step data)
    "temp": {"val_max": 40.0, "val_min": 5.0},  # °C — heatwave / cold
    "windspd": {"val_avg": 50.0},       # kmph — storm
}


async def get_pcode_by_latlon(client: httpx.AsyncClient, lat: float, lon: float) -> str | None:
    """Resolve a BMD PCODE for any lat/lon coordinate."""
    url = f"https://usf.bmd.gov.bd/Dashboard/getUpazilaByLatLon/{lat}/{lon}"
    try:
        resp = await client.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict):
            return data.get("PCODE") or data.get("pcode")
        return str(data).strip()
    except Exception as e:
        logger.warning("BMD PCODE lookup failed", lat=lat, lon=lon, error=str(e))
        return None


def _check_extreme(forecast_data: dict[str, list[dict]]) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    for param, steps in forecast_data.items():
        thresholds = EXTREME_THRESHOLDS.get(param)
        if not thresholds:
            continue
        for step in steps:
            for metric, threshold in thresholds.items():
                val = step.get(metric, 0) or 0
                label = ""
                if param == "rf" and val >= threshold:
                    label = "Heavy rainfall"
                elif param == "temp" and val >= threshold:
                    label = "Heatwave"
                elif param == "temp" and val <= threshold:
                    label = "Cold wave"
                elif param == "windspd" and val >= threshold:
                    label = "High wind / storm risk"
                if label:
                    alerts.append({
                        "param": param,
                        "label": label,
                        "value": val,
                        "step": step,
                        "threshold": threshold,
                    })
    return alerts


async def _scrape_bmd(client: httpx.AsyncClient) -> list[ScrapedItem]:
    items: list[ScrapedItem] = []
    params = "rf,temp,windspd"

    for pcode, upazila_name, division, *_ in BMD_SAMPLE_PCODES:
        url = f"{BMD_API}?SOURCE=BMDWRF&PARAM={params}&PCODE={pcode}&TIMEZONE=Asia/Dhaka"
        try:
            response = await client.get(url, timeout=15)
            response.raise_for_status()
            data = response.json()
        except Exception as e:
            logger.warning("BMD API failed", pcode=pcode, error=str(e))
            continue

        if "data" not in data or pcode not in data["data"]:
            continue

        forecast_data = data["data"][pcode].get("forecast_data", {})
        alerts = _check_extreme(forecast_data)

        for alert in alerts:
            step = alert["step"]
            content = (
                f"Weather alert: {alert['label']} detected for "
                f"{upazila_name}, {division}. "
                f"Parameter: {alert['param']}, "
                f"Value: {alert['value']:.1f} "
                f"(threshold: {alert['threshold']}). "
                f"Period: {step.get('step_start', '')[:10]} "
                f"to {step.get('step_end', '')[:10]}."
            )
            title = f"{alert['label']} — {upazila_name}, {division}"

            items.append(ScrapedItem(
                source_url=url,
                title=title,
                content=content,
                event_type="weather",
                source_name="bmd.gov.bd",
                credibility_score=_score_source("bmd.gov.bd"),
            ))

    logger.info("BMD scrape complete", upazilas_checked=len(BMD_SAMPLE_PCODES), alerts=len(items))
    return items


# ── Orchestrator ──────────────────────────────────────────────────────────────

async def scrape_all() -> list[ScrapedItem]:
    """Scrape all configured sources."""
    results: list[ScrapedItem] = []

    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as client:
        news_tasks = [
            _scrape_dailystar(client),
            _scrape_prothomalo(client),
            _scrape_bmd(client),
        ]

        for task_results in await asyncio.gather(*news_tasks, return_exceptions=True):
            if isinstance(task_results, Exception):
                logger.error("Scrape source failed", error=str(task_results))
                continue
            results.extend(task_results)

    logger.info("Scrape complete", total_items=len(results))
    return results
