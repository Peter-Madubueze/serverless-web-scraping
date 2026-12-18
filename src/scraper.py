"""Fetch and parse a public scraping-practice catalogue page."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

DEFAULT_TARGET_URL = "https://books.toscrape.com/"
ALLOWED_HOSTS = frozenset({"books.toscrape.com"})
USER_AGENT = (
    "serverless-web-scraping/1.0 "
    "(+https://github.com/Peter-Madubueze/serverless-web-scraping; "
    "educational AWS Lambda demo; one page per run)"
)
REQUEST_TIMEOUT_SECONDS = 15
MAX_BOOKS = 20

RATING_WORDS = {
    "One": 1,
    "Two": 2,
    "Three": 3,
    "Four": 4,
    "Five": 5,
}
PRICE_PATTERN = re.compile(r"([0-9]+(?:\.[0-9]+)?)")


class ScrapeError(Exception):
    """Raised when the target page cannot be fetched or parsed safely."""


def validate_target_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ScrapeError(f"Unsupported URL scheme: {parsed.scheme or '(none)'}")
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_HOSTS:
        raise ScrapeError(
            f"Host '{host}' is not allowed. This demo only scrapes books.toscrape.com."
        )
    return url


def fetch_page(url: str, session: requests.Session | None = None) -> str:
    """Download a single HTML page with a polite User-Agent and timeout."""
    validate_target_url(url)
    http = session or requests.Session()
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en",
    }
    try:
        response = http.get(url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ScrapeError(f"Failed to fetch {url}: {exc}") from exc

    content_type = response.headers.get("Content-Type", "")
    if "html" not in content_type.lower() and content_type:
        raise ScrapeError(f"Expected HTML from {url}, got Content-Type '{content_type}'")

    # requests defaults to ISO-8859-1 when the server omits a charset, which
    # mangles UTF-8 characters such as the pound sign on this catalogue.
    if not response.encoding or response.encoding.lower() in {"iso-8859-1", "latin-1"}:
        response.encoding = response.apparent_encoding or "utf-8"
    return response.text


def _parse_price(raw: str) -> dict[str, Any]:
    match = PRICE_PATTERN.search(raw.replace(",", ""))
    amount = float(match.group(1)) if match else None
    currency = "GBP" if "£" in raw else None
    return {"raw": raw.strip(), "amount": amount, "currency": currency}


def _parse_rating(classes: list[str]) -> int | None:
    for name in classes:
        if name in RATING_WORDS:
            return RATING_WORDS[name]
    return None


def parse_books(html: str, page_url: str) -> list[dict[str, Any]]:
    """Extract book listings from a Books to Scrape catalogue page."""
    soup = BeautifulSoup(html, "html.parser")
    books: list[dict[str, Any]] = []

    for article in soup.select("article.product_pod")[:MAX_BOOKS]:
        title_link = article.select_one("h3 a")
        price_el = article.select_one("p.price_color")
        availability_el = article.select_one("p.availability")
        rating_el = article.select_one("p.star-rating")

        title = ""
        product_url = page_url
        if title_link is not None:
            title = (title_link.get("title") or title_link.get_text(" ", strip=True)).strip()
            href = title_link.get("href") or ""
            product_url = urljoin(page_url, href)

        availability = " ".join(availability_el.get_text(" ", strip=True).split()) if availability_el else ""
        rating = _parse_rating(rating_el.get("class", []) if rating_el else [])
        price = _parse_price(price_el.get_text(" ", strip=True) if price_el else "")

        if not title:
            continue

        books.append(
            {
                "title": title,
                "price": price,
                "availability": availability,
                "in_stock": "in stock" in availability.lower(),
                "rating": rating,
                "product_url": product_url,
            }
        )

    if not books:
        raise ScrapeError("No book listings were found on the page.")
    return books


def scrape_catalogue(url: str = DEFAULT_TARGET_URL, session: requests.Session | None = None) -> dict[str, Any]:
    """Fetch one catalogue page and return a structured scrape result."""
    html = fetch_page(url, session=session)
    books = parse_books(html, url)
    scraped_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return {
        "source_url": url,
        "scraped_at": scraped_at,
        "item_count": len(books),
        "books": books,
    }
