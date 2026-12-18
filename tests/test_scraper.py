"""Unit tests and a live fetch against the public scraping-practice site."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from scraper import (
    DEFAULT_TARGET_URL,
    ScrapeError,
    parse_books,
    scrape_catalogue,
    validate_target_url,
)

FIXTURE = Path(__file__).parent / "fixtures" / "catalogue.html"


def test_validate_target_url_allows_practice_site() -> None:
    assert validate_target_url(DEFAULT_TARGET_URL) == DEFAULT_TARGET_URL


def test_validate_target_url_rejects_other_hosts() -> None:
    with pytest.raises(ScrapeError, match="not allowed"):
        validate_target_url("https://example.com/")


def test_parse_books_extracts_expected_fields() -> None:
    html = FIXTURE.read_text(encoding="utf-8")
    books = parse_books(html, DEFAULT_TARGET_URL)

    assert len(books) == 2
    first = books[0]
    assert first["title"] == "A Light in the Attic"
    assert first["price"] == {"raw": "£51.77", "amount": 51.77, "currency": "GBP"}
    assert first["availability"] == "In stock"
    assert first["in_stock"] is True
    assert first["rating"] == 3
    assert first["product_url"] == "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"


def test_parse_books_raises_when_no_listings() -> None:
    with pytest.raises(ScrapeError, match="No book listings"):
        parse_books("<html><body><p>empty</p></body></html>", DEFAULT_TARGET_URL)


def test_live_fetch_of_public_practice_page() -> None:
    """Hit the real public page once. The site is published for scraping practice."""
    result = scrape_catalogue(DEFAULT_TARGET_URL)

    assert result["source_url"] == DEFAULT_TARGET_URL
    assert result["item_count"] == 20
    assert len(result["books"]) == 20
    first = result["books"][0]
    assert first["title"]
    assert first["price"]["amount"] is not None
    assert first["price"]["raw"].startswith("£")
    assert first["price"]["currency"] == "GBP"
    assert first["product_url"].startswith("https://books.toscrape.com/")
    assert first["rating"] in {1, 2, 3, 4, 5}


@patch("app.s3_client")
def test_lambda_handler_stores_results_in_s3(mock_s3: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app

    monkeypatch.setenv("TARGET_URL", DEFAULT_TARGET_URL)
    monkeypatch.setenv("RESULTS_BUCKET", "example-results-bucket")
    monkeypatch.setenv("RESULTS_PREFIX", "scrapes")
    monkeypatch.delenv("LOCAL_OUTPUT_DIR", raising=False)
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)

    sample = {
        "source_url": DEFAULT_TARGET_URL,
        "scraped_at": "2026-12-18T21:00:00+00:00",
        "item_count": 1,
        "books": [{"title": "A Light in the Attic"}],
    }

    with patch("app.scrape_catalogue", return_value=sample):
        response = app.lambda_handler({}, None)

    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    assert body["ok"] is True
    assert body["item_count"] == 1
    mock_s3.put_object.assert_called_once()
    kwargs = mock_s3.put_object.call_args.kwargs
    assert kwargs["Bucket"] == "example-results-bucket"
    assert kwargs["Key"].startswith("scrapes/books-")
    stored = json.loads(kwargs["Body"].decode("utf-8"))
    assert stored["books"][0]["title"] == "A Light in the Attic"


def test_result_key_uses_compact_utc_timestamp() -> None:
    import app

    key = app._result_key("scrapes", "2026-12-18T21:00:00+00:00")
    assert key == "scrapes/books-2026-12-18T210000Z.json"


def test_lambda_handler_writes_local_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app

    monkeypatch.setenv("LOCAL_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv("TARGET_URL", DEFAULT_TARGET_URL)
    monkeypatch.delenv("RESULTS_BUCKET", raising=False)

    sample = {
        "source_url": DEFAULT_TARGET_URL,
        "scraped_at": "2026-12-18T21:00:00+00:00",
        "item_count": 1,
        "books": [{"title": "A Light in the Attic"}],
    }

    with patch("app.scrape_catalogue", return_value=sample):
        response = app.lambda_handler({}, None)

    assert response["statusCode"] == 200
    body = json.loads(response["body"])
    written = Path(body["stored_at"])
    assert written.exists()
    payload = json.loads(written.read_text(encoding="utf-8"))
    assert payload["item_count"] == 1
