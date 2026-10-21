"""
Backfill GK content for the last N days.

Usage:
    uv run python scripts/backfill_gk.py             # Last 30 days
    uv run python scripts/backfill_gk.py --days 7    # Last 7 days
"""

import argparse
import time
from datetime import datetime, timedelta


def backfill(days: int = 30):
    from agents.gk_scraper_agent import run_gk_scraper

    today = datetime.utcnow().date()
    print(f"Backfilling {days} days of GK content (current affairs only)")

    for i in range(days, 0, -1):
        date = (today - timedelta(days=i)).strftime("%Y-%m-%d")
        print(f"\n--- Day {days - i + 1}/{days}: {date} ---")
        try:
            run_gk_scraper(date)
        except Exception as e:
            print(f"  Failed for {date}: {e}")
        time.sleep(5)  # Throttle to respect rate limits

    print("\nBackfill complete.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill GK content")
    parser.add_argument("--days", type=int, default=30, help="Number of days to backfill")
    args = parser.parse_args()
    backfill(args.days)
