#!/usr/bin/env python3
"""Run the Lambda handler locally and write JSON results under ./output."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

os.environ.setdefault("LOCAL_OUTPUT_DIR", str(ROOT / "output"))
os.environ.setdefault("TARGET_URL", "https://books.toscrape.com/")
os.environ.setdefault("RESULTS_PREFIX", "scrapes")

from app import lambda_handler  # noqa: E402


def main() -> int:
    event_path = ROOT / "events" / "schedule.json"
    event = json.loads(event_path.read_text(encoding="utf-8"))
    response = lambda_handler(event, None)
    print(json.dumps(response, indent=2))
    return 0 if response.get("statusCode") == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
