"""AWS Lambda handler: scrape a public catalogue page and store JSON results."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from scraper import DEFAULT_TARGET_URL, ScrapeError, scrape_catalogue

LOGGER = logging.getLogger()
LOGGER.setLevel(logging.INFO)

s3_client = boto3.client("s3")


def _result_key(prefix: str, scraped_at: str) -> str:
    cleaned_prefix = prefix.strip("/")
    timestamp = scraped_at.replace("+00:00", "Z").replace(":", "")
    filename = f"books-{timestamp}.json"
    return f"{cleaned_prefix}/{filename}" if cleaned_prefix else filename


def _store_locally(payload: dict[str, Any], output_dir: str, key: str) -> str:
    destination = Path(output_dir) / key
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return str(destination)


def _store_in_s3(payload: dict[str, Any], bucket: str, key: str) -> str:
    body = json.dumps(payload, indent=2).encode("utf-8")
    s3_client.put_object(
        Bucket=bucket,
        Key=key,
        Body=body,
        ContentType="application/json",
        ServerSideEncryption="AES256",
    )
    return f"s3://{bucket}/{key}"


def lambda_handler(event: dict[str, Any] | None, context: Any) -> dict[str, Any]:
    """Scrape the configured catalogue page and persist the result.

    Environment variables:
      TARGET_URL: page to scrape (defaults to https://books.toscrape.com/)
      RESULTS_BUCKET: S3 bucket for JSON results (required in AWS Lambda)
      RESULTS_PREFIX: optional S3 key prefix (default: scrapes)
      LOCAL_OUTPUT_DIR: if set, write JSON to this local directory instead of S3
    """
    event = event or {}
    target_url = (
        event.get("target_url")
        or os.environ.get("TARGET_URL")
        or DEFAULT_TARGET_URL
    )
    bucket = os.environ.get("RESULTS_BUCKET", "").strip()
    prefix = os.environ.get("RESULTS_PREFIX", "scrapes")
    local_output_dir = os.environ.get("LOCAL_OUTPUT_DIR", "").strip()
    running_in_lambda = bool(os.environ.get("AWS_LAMBDA_FUNCTION_NAME"))

    LOGGER.info("Starting scrape of %s", target_url)

    try:
        payload = scrape_catalogue(target_url)
    except ScrapeError as exc:
        LOGGER.exception("Scrape failed")
        return {
            "statusCode": 502,
            "body": json.dumps({"ok": False, "error": str(exc)}),
        }

    key = _result_key(prefix, payload["scraped_at"])

    try:
        if local_output_dir:
            location = _store_locally(payload, local_output_dir, key)
        elif bucket:
            location = _store_in_s3(payload, bucket, key)
        elif running_in_lambda:
            raise RuntimeError("RESULTS_BUCKET is not configured.")
        else:
            location = _store_locally(payload, "output", key)
    except (BotoCoreError, ClientError, OSError, RuntimeError) as exc:
        LOGGER.exception("Failed to store scrape results")
        return {
            "statusCode": 500,
            "body": json.dumps({"ok": False, "error": str(exc)}),
        }

    summary = {
        "ok": True,
        "source_url": payload["source_url"],
        "scraped_at": payload["scraped_at"],
        "item_count": payload["item_count"],
        "stored_at": location,
        "completed_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    LOGGER.info("Stored %s books at %s", payload["item_count"], location)
    return {"statusCode": 200, "body": json.dumps(summary)}


if __name__ == "__main__":
    print(json.dumps(json.loads(lambda_handler({}, None)["body"]), indent=2))
