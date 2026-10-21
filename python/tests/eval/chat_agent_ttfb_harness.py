"""Chat Agent TTFB / streaming-latency harness.

Measures, per scenario, the user-perceived timing of the production chat graph:

  t_user_msg                 ──────────────────────────────────────►
                             ↑           ↑              ↑          ↑
                             │           │              │          │
                       tool_decision   retrieval   first_answer   done
                       (LLM call A)   (Neo4j)     (LLM call B
                                                  first token)
                       │←──────────────TTFB──────────────────►│
                       │←─────────────────total──────────────────►│

Why TTFB matters: streaming is on, so the user sees the answer stream as it
generates. Total wall-clock is misleading — what matters is the gap between
"send" and "first character of answer appears." After TTFB, tokens arrive at
~50-150 tok/s and the user reads while the model writes.

Targets (per user, 2026-05-03):
  - factoid TTFB         ≤ 3000 ms
  - longer/conceptual    ≤ 6000 ms

Run: cd python && uv run python tests/eval/chat_agent_ttfb_harness.py
"""
from __future__ import annotations
import asyncio, os, sys, time, uuid as uuid_mod, warnings, logging
from pathlib import Path
from datetime import datetime

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

logging.getLogger("neo4j").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.WARNING)
warnings.filterwarnings("ignore", category=DeprecationWarning)

from dotenv import load_dotenv
load_dotenv()

# Bypass Supabase credit checks in harness
import credits  # noqa: E402
credits.check_chat_messages = lambda user_id: (True, 9999)
credits.deduct_chat_message = lambda user_id, count=1: None

from langchain_core.messages import HumanMessage, AIMessage, AIMessageChunk, ToolMessage  # noqa: E402
from agents.chat_agent import chat_graph  # noqa: E402
from ingestion_workflow import get_neo4j_driver  # noqa: E402

BIOLOGY_DOC_ID = "biology-ch6-controlcoord"

SCENARIOS = [
    # (id, kind_label, question)
    ("factoid_goitre",       "factoid",       "What is goitre and what causes it?"),
    ("factoid_synapse",      "factoid",       "What is a synapse?"),
    ("factoid_brainstem",    "factoid",       "Which part of the brain controls heartbeat?"),
    ("conceptual_compare",   "conceptual",    "Compare the role of the medulla with the role of the reflex arc — how are they different?"),
    ("conceptual_voluntary", "conceptual",    "What's the difference between voluntary and involuntary actions?"),
    ("summarize_chapter",    "summarization", "Give me an overview of what this chapter covers — what are the main sections?"),
]


def _ensure_user_uploaded(uid: str, did: str) -> None:
    driver = get_neo4j_driver()
    with driver.session() as s:
        s.run(
            """
            MERGE (u:User {id: $uid})
            WITH u MATCH (d:Document {documentId: $did})
            MERGE (u)-[:UPLOADED]->(d)
            """, uid=uid, did=did,
        )


async def time_one(scenario_id: str, kind: str, question: str) -> dict:
    """Stream the chat graph and capture key latency milestones."""
    fresh_uuid = str(uuid_mod.uuid4())
    _ensure_user_uploaded(fresh_uuid, BIOLOGY_DOC_ID)
    thread_id = f"chat-{fresh_uuid}-{BIOLOGY_DOC_ID}"
    config = {"configurable": {"thread_id": thread_id}}

    t0 = time.time()
    t_first_tool_decision: float | None = None
    t_retrieval_start: float | None = None
    t_retrieval_done: float | None = None
    t_first_answer_token: float | None = None
    t_done: float | None = None

    tool_calls_seen: list[str] = []
    tool_results_seen: int = 0
    answer_chars = 0
    after_tool_results = False  # AIMessageChunks BEFORE this are tool-decision; AFTER are the final answer

    # astream_events surfaces the underlying ChatModel + Tool node events.
    async for event in chat_graph.astream_events(
        {"messages": [HumanMessage(content=question)]},
        config=config,
        version="v2",
    ):
        et = event["event"]
        now = time.time()

        if et == "on_chat_model_stream":
            chunk = event["data"].get("chunk")
            if not chunk:
                continue
            # Tool calls show up via additional_kwargs / tool_call_chunks
            tool_call_chunks = getattr(chunk, "tool_call_chunks", None)
            if tool_call_chunks and t_first_tool_decision is None:
                t_first_tool_decision = now
                for tc in tool_call_chunks:
                    if tc.get("name"):
                        tool_calls_seen.append(tc["name"])
            # Content chunk = part of an assistant message. The chunks AFTER
            # the tool execution are the streamed final answer.
            content = getattr(chunk, "content", "") or ""
            if content and after_tool_results and t_first_answer_token is None:
                t_first_answer_token = now
            if content and after_tool_results:
                answer_chars += len(content)

        elif et == "on_tool_start":
            if t_retrieval_start is None:
                t_retrieval_start = now

        elif et == "on_tool_end":
            t_retrieval_done = now
            tool_results_seen += 1
            after_tool_results = True

    t_done = time.time()

    # Compose breakdown
    def ms(t):
        return None if t is None else int((t - t0) * 1000)

    tool_decision_ms = ms(t_first_tool_decision)
    retrieval_start_ms = ms(t_retrieval_start)
    retrieval_done_ms = ms(t_retrieval_done)
    ttfb_ms = ms(t_first_answer_token)
    total_ms = ms(t_done)
    retrieval_dur_ms = (
        None if t_retrieval_start is None or t_retrieval_done is None
        else int((t_retrieval_done - t_retrieval_start) * 1000)
    )

    return {
        "id": scenario_id,
        "kind": kind,
        "question": question,
        "tool_calls": tool_calls_seen,
        "n_tool_results": tool_results_seen,
        "answer_chars": answer_chars,
        # milestones (relative to t0=user_msg)
        "tool_decision_ms": tool_decision_ms,
        "retrieval_start_ms": retrieval_start_ms,
        "retrieval_done_ms": retrieval_done_ms,
        "ttfb_ms": ttfb_ms,
        "total_ms": total_ms,
        # derived
        "retrieval_dur_ms": retrieval_dur_ms,
        "stream_ms": (None if ttfb_ms is None else total_ms - ttfb_ms),
    }


async def main():
    provider = os.getenv("CHAT_LLM_PROVIDER", "default")
    print(f"\n=== Chat Agent TTFB Harness ===  provider={provider}\n")
    rows = []
    for sid, kind, q in SCENARIOS:
        print(f"[{sid}] ({kind}) {q[:70]}")
        try:
            r = await time_one(sid, kind, q)
        except Exception as e:
            print(f"  ❌ {type(e).__name__}: {e}")
            continue
        rows.append(r)
        print(
            f"  tools={r['tool_calls']}  "
            f"tool_decision={r['tool_decision_ms']}ms  "
            f"retrieval={r['retrieval_dur_ms']}ms  "
            f"ttfb={r['ttfb_ms']}ms  "
            f"total={r['total_ms']}ms  "
            f"({r['answer_chars']} chars)"
        )

    # Compact summary table
    print("\n=== Summary (provider={}) ===\n".format(provider))
    header = f"| {'scenario':22s} | {'kind':14s} | {'tool_dec':>9s} | {'rag':>6s} | {'TTFB':>6s} | {'total':>6s} | {'stream':>7s} | chars |"
    print(header)
    print("|" + "|".join(["-" * (len(p) + 2) for p in header.strip("|").split("|")]) + "|")
    for r in rows:
        td = r["tool_decision_ms"]
        rg = r["retrieval_dur_ms"]
        tb = r["ttfb_ms"]
        tt = r["total_ms"]
        sm = r["stream_ms"]
        print(
            f"| {r['id']:22s} | {r['kind']:14s} | {str(td)+'ms':>9s} | "
            f"{str(rg)+'ms':>6s} | {str(tb)+'ms':>6s} | {str(tt)+'ms':>6s} | "
            f"{str(sm)+'ms':>7s} | {r['answer_chars']:5d} |"
        )

    # By-kind aggregate
    print()
    by_kind: dict[str, list[dict]] = {}
    for r in rows:
        by_kind.setdefault(r["kind"], []).append(r)
    for kind, items in by_kind.items():
        ttfbs = [it["ttfb_ms"] for it in items if it["ttfb_ms"] is not None]
        totals = [it["total_ms"] for it in items if it["total_ms"] is not None]
        if ttfbs:
            print(
                f"  {kind:14s}  avg_ttfb={sum(ttfbs)//len(ttfbs)}ms  "
                f"avg_total={sum(totals)//len(totals)}ms  (n={len(items)})"
            )

    # Persist machine-readable summary
    out_dir = Path(__file__).parent / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    import json
    out = out_dir / f"chat_ttfb_{provider.replace('/', '_')}_{ts}.json"
    out.write_text(json.dumps({"provider": provider, "ts": ts, "rows": rows}, indent=2))
    print(f"\nReport: {out}")


if __name__ == "__main__":
    asyncio.run(main())
