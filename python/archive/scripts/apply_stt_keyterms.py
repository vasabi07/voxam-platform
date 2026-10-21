"""
Apply stt_keyterms from stt_keyterms_data.json into the CLAT batch JSONs.

Reads `stt_keyterms_data.json` (top-level keys = batch filename stems), and
for each batch+passage in that data, sets `passage["stt_keyterms"]` on the
matching batch JSON file. Idempotent.

Usage:
  uv run python scripts/apply_stt_keyterms.py             # apply all
  uv run python scripts/apply_stt_keyterms.py --batch clat_legal_reasoning_batch1
  uv run python scripts/apply_stt_keyterms.py --dry-run   # show what would change
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).parent
DATA_FILE = SCRIPTS_DIR / "stt_keyterms_data.json"


def load_data() -> dict:
    with open(DATA_FILE) as f:
        data = json.load(f)
    # Drop comment keys
    return {k: v for k, v in data.items() if not k.startswith("_")}


def apply_to_batch(batch_stem: str, passage_terms: dict[str, list[str]], dry_run: bool) -> tuple[int, int]:
    """Inject stt_keyterms into the batch file. Returns (matched, missing) counts."""
    batch_path = SCRIPTS_DIR / f"{batch_stem}.json"
    if not batch_path.exists():
        print(f"  ⚠️  {batch_path.name} not found, skipping")
        return 0, len(passage_terms)

    with open(batch_path) as f:
        batch = json.load(f)

    passages_by_id = {p["id"]: p for p in batch.get("passages", [])}
    matched = 0
    missing: list[str] = []

    for pid, terms in passage_terms.items():
        if pid not in passages_by_id:
            missing.append(pid)
            continue
        passages_by_id[pid]["stt_keyterms"] = list(terms)
        matched += 1

    if missing:
        print(f"  ⚠️  {len(missing)} passage IDs in data file but not in {batch_path.name}: {missing}")

    if not dry_run:
        with open(batch_path, "w") as f:
            json.dump(batch, f, indent=2, ensure_ascii=False)
            f.write("\n")
        print(f"  ✓ Wrote {matched} stt_keyterms updates to {batch_path.name}")
    else:
        print(f"  [dry-run] Would update {matched} passages in {batch_path.name}")

    return matched, len(missing)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch", help="Only apply to this batch (e.g. clat_legal_reasoning_batch1)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    data = load_data()
    if args.batch:
        if args.batch not in data:
            sys.exit(f"❌ {args.batch} not found in {DATA_FILE.name}")
        data = {args.batch: data[args.batch]}

    if not data:
        sys.exit(f"❌ No batches with keyterms in {DATA_FILE.name}")

    total_matched = 0
    for batch_stem, passage_terms in data.items():
        print(f"\n=== {batch_stem} ({len(passage_terms)} passages) ===")
        matched, _ = apply_to_batch(batch_stem, passage_terms, args.dry_run)
        total_matched += matched

    print(f"\n✅ Done — {total_matched} passages updated across {len(data)} batches")


if __name__ == "__main__":
    main()
