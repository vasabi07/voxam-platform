"""
Post GK cards to Instagram manually.

Usage:
    uv run python scripts/post_to_instagram.py                    # Today
    uv run python scripts/post_to_instagram.py --date 2026-04-18  # Specific date
    uv run python scripts/post_to_instagram.py --date 2026-04-18 --dry-run  # Preview only
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# Add python/ to path so services/ is importable
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv

load_dotenv()


def main():
    parser = argparse.ArgumentParser(description="Post GK cards to Instagram")
    parser.add_argument("--date", type=str, default=None, help="Date (YYYY-MM-DD)")
    parser.add_argument("--dry-run", action="store_true", help="Preview caption without posting")
    args = parser.parse_args()

    date = args.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")

    # Check cards exist
    output_dir = Path(__file__).parent.parent.parent / "marketing" / "output" / date
    if not output_dir.exists():
        print(f"No cards found for {date} at {output_dir}")
        return

    cards = sorted(output_dir.glob("post_*.png"))
    print(f"Found {len(cards)} cards for {date}")

    if args.dry_run:
        from services.instagram import generate_caption
        caption = generate_caption(date)
        print(f"\n--- Caption Preview ---\n{caption}\n--- End ---")
        print(f"\nCards: {[c.name for c in cards]}")
        return

    from services.instagram import post_to_instagram
    result = post_to_instagram(date)

    print(f"\nResult: {json.dumps(result, indent=2)}")


if __name__ == "__main__":
    main()
