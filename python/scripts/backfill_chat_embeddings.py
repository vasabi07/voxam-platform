"""Embed ChatMessage rows that have no embedding yet, for recall_history (services/chat_recall.py).

New messages are embedded when a turn is saved; this fills rows saved before that existed.
text-embedding-3-small costs $0.02 per 1M tokens: 10,000 messages of ~300 tokens is about $0.06.

    uv run python scripts/backfill_chat_embeddings.py            # dry run: counts only
    uv run python scripts/backfill_chat_embeddings.py --apply    # embed and store
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv

load_dotenv()
from services.chat_recall import _connect, embed_messages_sync  # noqa: E402

BATCH = 100


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    with _connect() as conn, conn.cursor() as cur:
        cur.execute('SELECT id, role, content, quote FROM "ChatMessage" '
                    "WHERE embedding IS NULL AND coalesce(content, '') <> '' ORDER BY \"createdAt\"")
        rows = [dict(zip(("id", "role", "content", "quote"), r)) for r in cur.fetchall()]
    chars = sum(len(r["content"]) for r in rows)
    print(f"{len(rows)} messages without an embedding, ~{chars // 4} tokens, ~${chars / 4 / 1e6 * 0.02:.4f}")
    if not args.apply:
        print("dry run; pass --apply to embed")
        return
    done = 0
    for i in range(0, len(rows), BATCH):
        done += embed_messages_sync(rows[i:i + BATCH])
        print(f"  embedded {done}/{len(rows)}")


if __name__ == "__main__":
    main()
