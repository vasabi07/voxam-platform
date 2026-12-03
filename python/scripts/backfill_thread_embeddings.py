"""Embed each chat's title + memory so recall_history can pick the chats worth searching (services/chat_recall.py).

New and updated chats are embedded when their memory changes; this fills chats saved before that existed
and chats whose embedding is missing. A chat with no memory and no summary has nothing to embed and is skipped
(it stays reachable because recall always includes the most recent chats).
text-embedding-3-small costs $0.02 per 1M tokens: a thousand chats of ~600 tokens is about $0.01.

    uv run python scripts/backfill_thread_embeddings.py            # dry run: counts only
    uv run python scripts/backfill_thread_embeddings.py --apply    # embed and store
    uv run python scripts/backfill_thread_embeddings.py --apply --all    # redo every chat, not only the missing ones
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv

load_dotenv()
from services.chat_recall import _connect, embed_threads_sync, thread_signature  # noqa: E402

BATCH = 50


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--all", action="store_true", help="re-embed chats that already have an embedding")
    args = ap.parse_args()
    where = "" if args.all else 'WHERE "summaryEmbedding" IS NULL'
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(f'SELECT id, title, memory, summary FROM "ChatThread" {where} ORDER BY "lastMessageAt"')
        rows = [dict(zip(("id", "title", "memory", "summary"), r)) for r in cur.fetchall()]
    todo = [r for r in rows if thread_signature(r["title"], r["memory"], r["summary"])]
    print(f"{len(rows)} chat(s) selected, {len(todo)} with something to embed, {len(rows) - len(todo)} empty")
    if not args.apply:
        print("Dry run. Pass --apply to embed.")
        return
    done = 0
    for i in range(0, len(todo), BATCH):
        done += embed_threads_sync(todo[i:i + BATCH])
        print(f"  embedded {done}/{len(todo)}", flush=True)
    print("Done.")


if __name__ == "__main__":
    main()
