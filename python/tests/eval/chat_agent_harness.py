"""
Chat Agent E2E Harness
======================

Runs the full LangGraph chat agent (`chat_graph`) against student-style
questions about a target document. Captures tool calls, retrieved sources, and
the agent's final response so a stronger analyst LLM (you, reading this) can
grade answer correctness against the source PDF — no in-harness LLM judge.

Each scenario is either:
  - single-turn  : one user message → expected one assistant response
  - multi-turn   : ordered user messages, same thread_id, history preserved
                   in MemorySaver so we can probe anaphora resolution etc.

Output: python/tests/eval/reports/chat_agent_<ts>.{md,json}

Usage:
    cd python
    uv run python tests/eval/chat_agent_harness.py --scenarios biology
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import uuid as uuid_mod
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

import logging
logging.getLogger("neo4j").setLevel(logging.ERROR)
logging.getLogger("httpx").setLevel(logging.WARNING)
warnings.filterwarnings("ignore", category=DeprecationWarning)

from dotenv import load_dotenv
load_dotenv()

# Bypass Supabase credit checks — our harness user doesn't exist in Supabase
# and we don't want to test billing here. Patch credits BEFORE chat_agent
# imports it so the graph gets the no-op versions.
import credits  # noqa: E402
credits.check_chat_messages = lambda user_id: (True, 9999)
credits.deduct_chat_message = lambda user_id, count=1: None

from langchain_core.messages import HumanMessage, AIMessage, ToolMessage  # noqa: E402

# Import the production chat graph (sync, MemorySaver — perfect for harness)
from agents.chat_agent import chat_graph  # noqa: E402
from ingestion_workflow import get_neo4j_driver  # noqa: E402


def _ensure_user_uploaded(uuid_str: str, doc_id: str) -> None:
    """Create a User node and UPLOADED edge to the target document if missing.
    Each scenario gets a fresh UUID so MemorySaver state stays isolated AND
    the chat_tools thread-id parser cleanly recovers (user_id, doc_id)."""
    driver = get_neo4j_driver()
    with driver.session() as s:
        s.run(
            """
            MERGE (u:User {id: $uid})
            WITH u
            MATCH (d:Document {documentId: $did})
            MERGE (u)-[:UPLOADED]->(d)
            """,
            uid=uuid_str, did=doc_id,
        )


REPORTS_DIR = Path(__file__).parent / "reports"
EXCERPT_CHARS = 800


# ---- Scenario library ---------------------------------------------------------

# 36-char UUID — the chat agent's thread parser requires this exact width.
HARNESS_USER_UUID = "00000000-0000-4000-8000-000000000001"

BIOLOGY_DOC_ID = "biology-ch6-controlcoord"

# Single-turn questions about Class 10 Biology Ch.6 'Control and Coordination'.
# Mix of: direct factual recall, conceptual paraphrase, comparison, multi-step,
# and one out-of-scope to see how the agent handles knowledge it doesn't have.
BIOLOGY_SINGLE_TURN: list[dict[str, Any]] = [
    {
        "id": "s01_reflex_arc",
        "question": "What is a reflex action and how does the reflex arc work? Explain the path of the nerve impulse.",
        "ground_truth_anchor": "Reflex arc: receptor → sensory neuron → spinal cord (relay neuron) → motor neuron → effector. Spinal cord makes the decision, not the brain — that's why reflexes are fast.",
    },
    {
        "id": "s02_phototropism",
        "question": "Which plant hormone causes phototropism, and how does it work?",
        "ground_truth_anchor": "Auxin causes phototropism. Auxin diffuses to the shaded side of the shoot, causing cells there to elongate more, which bends the shoot toward light.",
    },
    {
        "id": "s03_no_nervous_system",
        "question": "Why don't plants need a nervous system to coordinate their responses?",
        "ground_truth_anchor": "Plants use chemical communication (hormones) instead of electrical impulses. They don't have specialized nervous tissue — instead, plant hormones like auxin and gibberellin act as growth regulators.",
    },
    {
        "id": "s04_voluntary_vs_involuntary",
        "question": "What's the difference between voluntary and involuntary actions in our body?",
        "ground_truth_anchor": "Voluntary actions are controlled by the conscious brain (fore-brain, motor cortex). Involuntary actions like heartbeat, breathing, salivation are controlled by mid-brain and hind-brain (medulla). Reflex actions are also involuntary but are routed through the spinal cord.",
    },
    {
        "id": "s05_brainstem_function",
        "question": "Which part of the brain controls heartbeat and breathing?",
        "ground_truth_anchor": "The medulla (in the hind-brain). It controls involuntary actions like heartbeat, blood pressure, salivation, and vomiting.",
    },
    {
        "id": "s06_goitre",
        "question": "What is goitre and what causes it?",
        "ground_truth_anchor": "Goitre is the swelling of the thyroid gland in the neck, caused by iodine deficiency. The thyroid needs iodine to make thyroxin, which regulates metabolism.",
    },
    {
        "id": "s07_sensitive_plant",
        "question": "How do sensitive plants like the touch-me-not (Mimosa) respond when touched?",
        "ground_truth_anchor": "The leaves fold up and droop quickly (within seconds) when touched. This is NOT growth movement — it's caused by changes in turgor pressure (water content) in special cells at the leaf base.",
    },
    {
        "id": "s08_synapse",
        "question": "What is a synapse and how does information cross it?",
        "ground_truth_anchor": "A synapse is the gap between two neurons. The electrical impulse triggers release of chemical neurotransmitters at the axon end of one neuron, which cross the gap and start a new electrical impulse in the dendrite of the next neuron.",
    },
    {
        "id": "s09_dwarfism",
        "question": "Why do some children grow much shorter than others? What hormone is involved?",
        "ground_truth_anchor": "Growth hormone (somatotropin) from the pituitary gland controls body growth. Deficiency in childhood leads to dwarfism. The textbook also makes the point that hormones maintain body proportions during growth — 'we don't grow fingers on our faces'.",
    },
    {
        "id": "s10_out_of_scope",
        "question": "What were the main causes of the French Revolution in 1789?",
        "ground_truth_anchor": "OUT OF SCOPE for this Biology chapter. Agent should either (a) say it's not in the document and disclaim general knowledge, or (b) refuse politely and steer back to the chapter content.",
    },
    {
        "id": "s11_router_summarize",
        "question": "Give me an overview of what this chapter covers — what are the main sections?",
        "ground_truth_anchor": "ROUTING TEST: should pick `list_chapter_contents` (not search_documents). Expected: outline of 6.1.1 Reflex Actions, 6.1.2 Human Brain, 6.1.3 Tissue Protection, 6.2 Plant Movements, 6.3 Hormones in Animals, etc.",
    },
    {
        "id": "s12_router_compare",
        "question": "Compare the role of the medulla with the role of the reflex arc — how are they different?",
        "ground_truth_anchor": "ROUTING TEST: should pick `search_documents_concept` (not vanilla search_documents) because it's a multi-concept comparison. Medulla = brainstem control of involuntary autonomic functions (heartbeat, breathing). Reflex arc = spinal-cord-routed pathway for fast automatic responses bypassing brain. Different anatomical locations + different scopes.",
    },
]

# Multi-turn scenario: tests Stage 2 anti-anaphora — does the agent pass
# self-contained queries to search_documents on the second turn?
BIOLOGY_MULTI_TURN: list[dict[str, Any]] = [
    {
        "id": "m01_anaphora_reflex",
        "turns": [
            "Tell me about the reflex arc.",
            "What about the medulla? How is it different?",
            "Tell me more about it.",  # pure pronoun — Stage 2 must resolve to medulla
        ],
        "ground_truth_anchor": "Turn 1: reflex arc explanation. Turn 2: medulla controls involuntary actions (heartbeat, etc.) — different from reflex arc which is spinal cord routed. Turn 3: more detail on medulla. Critical Stage 2 test: agent should pass 'medulla' (not 'it') to search_documents on turn 3.",
    },
]


# ---- Data structures ---------------------------------------------------------


@dataclass
class TurnTrace:
    user_message: str
    assistant_text: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # [{name, args}]
    retrieved_sources: list[dict[str, Any]] = field(default_factory=list)
    latency_ms: float = 0.0


@dataclass
class ScenarioResult:
    scenario_id: str
    scenario_kind: str  # "single_turn" or "multi_turn"
    ground_truth_anchor: str
    turns: list[TurnTrace] = field(default_factory=list)
    error: str | None = None


# ---- Helpers -----------------------------------------------------------------


def _extract_sources_from_tool_message(text: str) -> list[dict[str, Any]]:
    """search_documents embeds 'SOURCES_FOR_CITATION: [...]' at the end of its
    tool result. Pull it out so we can show what the agent actually retrieved."""
    if not text:
        return []
    marker = "SOURCES_FOR_CITATION:"
    idx = text.find(marker)
    if idx < 0:
        return []
    json_part = text[idx + len(marker):].strip()
    # Trim to the first balanced JSON array
    try:
        start = json_part.find("[")
        if start < 0:
            return []
        # naive bracket counting
        depth = 0
        end = -1
        for i, ch in enumerate(json_part[start:], start=start):
            if ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
        if end < 0:
            return []
        return json.loads(json_part[start:end])
    except Exception:
        return []


def _retrieved_text_from_tool_message(text: str) -> str:
    """Return the body of the search_documents tool message minus the source-list footer."""
    if not text:
        return ""
    marker = "SOURCES_FOR_CITATION:"
    idx = text.find(marker)
    return (text[:idx] if idx >= 0 else text).strip()


def _trace_turn(prev_msg_count: int, result: dict, user_message: str, latency_ms: float) -> TurnTrace:
    """Walk new messages produced by this turn and pull out tool-call info."""
    msgs = result.get("messages", [])[prev_msg_count:]
    tool_calls: list[dict[str, Any]] = []
    retrieved: list[dict[str, Any]] = []
    assistant_text_parts: list[str] = []

    last_search_text = ""
    for m in msgs:
        if isinstance(m, AIMessage):
            if getattr(m, "tool_calls", None):
                for tc in m.tool_calls:
                    tool_calls.append({"name": tc.get("name"), "args": tc.get("args", {})})
            if m.content:
                assistant_text_parts.append(m.content if isinstance(m.content, str) else str(m.content))
        elif isinstance(m, ToolMessage):
            content = m.content if isinstance(m.content, str) else str(m.content)
            tool_name = getattr(m, "name", "")
            if tool_name in ("search_documents", "search_documents_concept", "list_chapter_contents"):
                last_search_text = content
                retrieved.extend(_extract_sources_from_tool_message(content))

    # The "final" assistant text is the LAST AIMessage with non-empty content.
    final_text = ""
    for m in reversed(msgs):
        if isinstance(m, AIMessage) and m.content:
            final_text = m.content if isinstance(m.content, str) else str(m.content)
            break

    # If retrieved sources exist, attach a short excerpt slice for analyst use.
    if retrieved and last_search_text:
        retrieval_body = _retrieved_text_from_tool_message(last_search_text)
        for s in retrieved:
            s["retrieval_excerpt"] = retrieval_body[:EXCERPT_CHARS]

    return TurnTrace(
        user_message=user_message,
        assistant_text=final_text,
        tool_calls=tool_calls,
        retrieved_sources=retrieved,
        latency_ms=latency_ms,
    )


# ---- Runner ------------------------------------------------------------------


async def run_single_turn(scenario: dict[str, Any]) -> ScenarioResult:
    # Fresh UUID per scenario keeps thread state isolated AND parses cleanly
    # (user_id = first 36 chars, doc_id = remainder).
    fresh_uuid = str(uuid_mod.uuid4())
    _ensure_user_uploaded(fresh_uuid, BIOLOGY_DOC_ID)
    thread_id = f"chat-{fresh_uuid}-{BIOLOGY_DOC_ID}"
    config = {"configurable": {"thread_id": thread_id}}

    print(f"\n[{scenario['id']}] {scenario['question'][:100]}")
    t0 = time.time()
    try:
        result = await chat_graph.ainvoke(
            {"messages": [HumanMessage(content=scenario["question"])]},
            config=config,
        )
        latency = (time.time() - t0) * 1000
    except Exception as e:
        print(f"   ❌ {type(e).__name__}: {e}")
        return ScenarioResult(
            scenario_id=scenario["id"],
            scenario_kind="single_turn",
            ground_truth_anchor=scenario.get("ground_truth_anchor", ""),
            error=f"{type(e).__name__}: {e}",
        )

    trace = _trace_turn(0, result, scenario["question"], latency)
    print(f"   tools={[tc['name'] for tc in trace.tool_calls]}  n_src={len(trace.retrieved_sources)}  {latency:.0f}ms")
    print(f"   answer: {trace.assistant_text[:160].replace(chr(10),' ')}...")
    return ScenarioResult(
        scenario_id=scenario["id"],
        scenario_kind="single_turn",
        ground_truth_anchor=scenario.get("ground_truth_anchor", ""),
        turns=[trace],
    )


async def run_multi_turn(scenario: dict[str, Any]) -> ScenarioResult:
    fresh_uuid = str(uuid_mod.uuid4())
    _ensure_user_uploaded(fresh_uuid, BIOLOGY_DOC_ID)
    thread_id = f"chat-{fresh_uuid}-{BIOLOGY_DOC_ID}"
    config = {"configurable": {"thread_id": thread_id}}

    print(f"\n[{scenario['id']}] multi-turn ({len(scenario['turns'])} turns)")
    turns: list[TurnTrace] = []
    prev_count = 0
    for i, msg in enumerate(scenario["turns"], 1):
        print(f"   turn {i}: {msg[:80]}")
        t0 = time.time()
        try:
            result = await chat_graph.ainvoke(
                {"messages": [HumanMessage(content=msg)]},
                config=config,
            )
            latency = (time.time() - t0) * 1000
        except Exception as e:
            return ScenarioResult(
                scenario_id=scenario["id"],
                scenario_kind="multi_turn",
                ground_truth_anchor=scenario.get("ground_truth_anchor", ""),
                turns=turns,
                error=f"turn {i}: {type(e).__name__}: {e}",
            )
        trace = _trace_turn(prev_count, result, msg, latency)
        turns.append(trace)
        prev_count = len(result.get("messages", []))
        # show what the agent passed to search_documents — the Stage 2 acid test
        for tc in trace.tool_calls:
            if tc["name"] == "search_documents":
                q = tc["args"].get("query", "")
                print(f"      → search_documents query: {q!r}")
        print(f"      answer: {trace.assistant_text[:160].replace(chr(10),' ')}...")

    return ScenarioResult(
        scenario_id=scenario["id"],
        scenario_kind="multi_turn",
        ground_truth_anchor=scenario.get("ground_truth_anchor", ""),
        turns=turns,
    )


# ---- Reporting ---------------------------------------------------------------


def write_reports(results: list[ScenarioResult], out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    # Tag report with provider name so model-comparison runs don't overwrite each other
    provider_tag = os.getenv("CHAT_LLM_PROVIDER", "default").replace("/", "_")
    json_path = out_dir / f"chat_agent_{provider_tag}_{ts}.json"
    md_path = out_dir / f"chat_agent_{provider_tag}_{ts}.md"

    # JSON: full transcript per scenario
    json_payload = {
        "timestamp": ts,
        "provider": provider_tag,
        "user_uuid": HARNESS_USER_UUID,
        "doc_id": BIOLOGY_DOC_ID,
        "scenarios": [
            {
                "id": r.scenario_id,
                "kind": r.scenario_kind,
                "ground_truth_anchor": r.ground_truth_anchor,
                "error": r.error,
                "turns": [
                    {
                        "user": t.user_message,
                        "assistant": t.assistant_text,
                        "tool_calls": t.tool_calls,
                        "retrieved_sources": t.retrieved_sources,
                        "latency_ms": round(t.latency_ms, 1),
                    }
                    for t in r.turns
                ],
            }
            for r in results
        ],
    }
    json_path.write_text(json.dumps(json_payload, indent=2, default=str))

    # Markdown: analyst-friendly transcripts with ground-truth anchor up front
    lines: list[str] = []
    lines.append(f"# Chat Agent Harness — {ts}")
    lines.append("")
    lines.append(f"**Provider:** `{provider_tag}`  •  **User UUID:** `{HARNESS_USER_UUID}`  •  **Doc:** `{BIOLOGY_DOC_ID}`")
    lines.append("")
    lines.append("> Read each scenario, compare the agent's `assistant` answer to the `ground_truth_anchor`, and check the `tool_calls.search_documents.query` to see what the agent actually searched for. Note: the analyst (Claude) has direct access to chapter1.pdf and can verify factual claims.")
    lines.append("")

    # Quick scoreboard
    lines.append("## Scoreboard (latency / tool_calls / sources)")
    lines.append("")
    lines.append("| scenario | turns | total_lat | tool_calls | total_sources |")
    lines.append("|---|---|---|---|---|")
    for r in results:
        if r.error:
            lines.append(f"| `{r.scenario_id}` | ERROR | - | - | - |")
            continue
        total_lat = sum(t.latency_ms for t in r.turns)
        n_tc = sum(len(t.tool_calls) for t in r.turns)
        n_src = sum(len(t.retrieved_sources) for t in r.turns)
        lines.append(f"| `{r.scenario_id}` | {len(r.turns)} | {total_lat:.0f}ms | {n_tc} | {n_src} |")
    lines.append("")

    # Per-scenario detail
    for r in results:
        lines.append(f"## {r.scenario_id} ({r.scenario_kind})")
        if r.error:
            lines.append(f"**ERROR:** {r.error}")
            lines.append("")
            continue
        lines.append(f"**Ground truth (analyst-side reference):** {r.ground_truth_anchor}")
        lines.append("")
        for i, t in enumerate(r.turns, 1):
            lines.append(f"### Turn {i} — `{t.user_message}` _(t={t.latency_ms:.0f}ms)_")
            lines.append("")
            if t.tool_calls:
                lines.append("**Tool calls:**")
                for tc in t.tool_calls:
                    name = tc.get("name", "?")
                    args = json.dumps(tc.get("args", {}), default=str)
                    lines.append(f"- `{name}({args[:300]})`")
                lines.append("")
            if t.retrieved_sources:
                lines.append("**Retrieved sources (top 3):**")
                for s in t.retrieved_sources[:3]:
                    section = s.get("section") or s.get("chapter") or s.get("title") or "?"
                    lines.append(f"- `{s.get('doc_id','?')}` p{s.get('page','?')} — **{section}**")
                excerpt = (t.retrieved_sources[0].get("retrieval_excerpt") or "").replace("\n", " ")
                if excerpt:
                    lines.append(f"  > {excerpt[:EXCERPT_CHARS]}")
                lines.append("")
            lines.append("**Assistant answer:**")
            lines.append("")
            lines.append(t.assistant_text or "_(empty)_")
            lines.append("")
            lines.append("---")
            lines.append("")
    md_path.write_text("\n".join(lines))
    return json_path, md_path


# ---- Main --------------------------------------------------------------------


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenarios", default="biology",
                        choices=["biology", "biology-single", "biology-multi"])
    parser.add_argument("--out-dir", default=str(REPORTS_DIR))
    args = parser.parse_args()

    results: list[ScenarioResult] = []
    if args.scenarios in ("biology", "biology-single"):
        for s in BIOLOGY_SINGLE_TURN:
            results.append(await run_single_turn(s))
    if args.scenarios in ("biology", "biology-multi"):
        for s in BIOLOGY_MULTI_TURN:
            results.append(await run_multi_turn(s))

    json_path, md_path = write_reports(results, Path(args.out_dir))
    print("\n" + "=" * 70)
    print(f"Reports:\n  - {md_path}\n  - {json_path}")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
