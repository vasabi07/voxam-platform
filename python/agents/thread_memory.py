"""Structured thread memory for the chat agent (docs/topics/chat_memory_and_fixes_plan.html, P2 + P3).

Before: one free-text summary, 3-5 sentences about topics, written only after 20 conversation
messages. It dropped the details a student comes back for (which answer they got wrong, the
date they mentioned, the list the agent gave), and turns 4-10 were in neither the window nor
the summary.

Now every thread keeps a small typed record next to the summary:

    goal            what the student is working towards
    student_facts   things the student said about themselves (name, class, exam date ...)
    topics          topics covered, in order
    checks          every claim or answer of the student that the agent judged, with the verdict
                    and the correction
    key_points      content the agent gave that the student may point back to (numbered lists,
                    definitions, numbers), stored compactly
    pending         things left open (an offer the student has not answered yet)
    narrative       the running summary (also mirrored to ChatThread.summary)

How it is kept:
- Every MEMORY_EVERY_TURNS completed turns, one model call reads only the turns not folded in yet
  and returns a *delta*: new or changed items. Code merges the delta. The model never rewrites or
  deletes the stored lists, so an early fact cannot be dropped by a later update; only `pending`
  items can be closed, and only by naming them.
- Each item records the id of the student's message it came from and the date.
- The boundary is a message id (`summarized_through_id`), not a position, because the Redis
  checkpoint and the Postgres rows hold different message lists.
- The record is always in the agent's prompt (about 300-600 tokens) and is mirrored to
  ChatThread.memory, so it survives Redis expiry.
"""

from __future__ import annotations

import json
import re
import traceback
from datetime import date, datetime, timezone
from typing import Literal, Optional

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field

from agents.chat_history import conversation_text, split_turns

MEMORY_EVERY_TURNS = 2        # fold new turns into memory once this many are waiting
MAX_TURNS_PER_UPDATE = 12     # a long backlog (old thread, first run) is folded in chunks
CAPS = {"topics": 30, "checks": 30, "key_points": 12, "student_facts": 20, "pending": 8}
KEY_POINT_MAX_CHARS = 300  # a key point is a reminder, not a copy of the answer


# ────────────────────────────────────────────────────────────────────
# What the model returns (a delta, not the whole record)
# ────────────────────────────────────────────────────────────────────

class Fact(BaseModel):
    key: str = Field(description="Short label, e.g. 'name', 'class', 'science exam date'.")
    value: str = Field(description="The value, as the student stated it.")
    msg_id: str = Field(default="", description="The [id] of the student message this came from.")


class Check(BaseModel):
    claim: str = Field(description="What the student said or answered, in a few words.")
    verdict: Literal["correct", "wrong", "partly correct"]
    correction: str = Field(default="", description="The right answer when wrong or partly correct; empty when correct.")
    topic: str = Field(default="", description="Topic, a few words.")
    by: str = Field(default="student", description="Who made the claim: 'student', or the person the student was repeating, e.g. 'the student's friend', 'the teacher'.")
    msg_id: str = Field(default="", description="The [id] of the student message this came from.")


class KeyPoint(BaseModel):
    key: str = Field(description="Short label, e.g. 'ways plants respond to stimuli (list)'.")
    value: str = Field(description="At most 300 characters. For a list: every item in order, a few words each: '1) ... 2) ... 3) ...'.")
    msg_id: str = Field(default="", description="The [id] of the student message this came from.")


class MemoryDelta(BaseModel):
    goal: str = Field(default="", description="The student's goal if stated or changed in these turns, else empty.")
    student_facts: list[Fact] = Field(default_factory=list, description="Facts the student stated about themselves in these turns: name, class, exam dates, preferences, difficulties.")
    topics: list[str] = Field(default_factory=list, description="Topics discussed in these turns, short names.")
    checks: list[Check] = Field(default_factory=list, description="Every claim or answer of the student in these turns that the assistant judged right or wrong.")
    key_points: list[KeyPoint] = Field(default_factory=list, description="Only lists, numbers and named definitions the assistant gave that the student may point back to ('the second point', 'that number'). Not a copy of every answer.")
    pending: list[str] = Field(default_factory=list, description="Things left open at the end of these turns, e.g. the assistant offered a quiz and the student has not answered.")
    resolved: list[str] = Field(default_factory=list, description="Items from the existing 'pending' list that these turns closed. Copy their text exactly.")
    narrative: str = Field(description="Updated summary of the whole conversation so far in 3-6 sentences: the existing summary plus these turns.")


MEMORY_PROMPT = """You keep the memory of a study chat between a student and an assistant. Today is {today}.

EXISTING MEMORY (already stored; do not repeat items that are unchanged):
{existing}

NEW TURNS TO ADD (the [id] before each student message is its message id):
{conversation}

Return only what these new turns add or change:
- student_facts: anything the student said about themselves (name, class, exam or test dates, goals, what they find hard). Keep dates exactly as stated.
- checks: every time the student stated something or answered a question and the assistant said it was right, wrong or partly right. Record the student's claim, the verdict and the correction. A student who asks "X, right?" and is told no is a wrong check. When the student repeats what someone else said ("my friend says ...", "my teacher told me ..."), record that person in by; leave by as "student" for the student's own claims.
- key_points: only things the student may point back to by position or name: any list the assistant gave (every item in its original order, a few words each), numbers, named definitions. At most 300 characters each. Do NOT copy ordinary answers: topics already record what was explained.
- pending: anything left open at the end; resolved: existing pending items these turns closed.
- narrative: rewrite the summary to cover the whole conversation so far in 3-6 sentences, keeping the existing summary's facts.
Use only what is in the turns. Leave a field empty when nothing applies."""


# ────────────────────────────────────────────────────────────────────
# Merge (code, not the model)
# ────────────────────────────────────────────────────────────────────

def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def empty_memory() -> dict:
    return {"goal": "", "student_facts": [], "topics": [], "checks": [], "key_points": [],
            "pending": [], "narrative": "", "updated_at": None, "turns_folded": 0}


def merge_memory(memory: Optional[dict], delta: MemoryDelta, *, source_ids: list[str], day: str) -> dict:
    """Merge a delta into the stored memory. Pure; returns a new dict.

    `source_ids` are the student-message ids of the folded turns; an item's msg_id is kept only
    if it is one of them (otherwise the last one is used)."""
    mem = json.loads(json.dumps(memory)) if memory else empty_memory()
    for k, v in empty_memory().items():
        mem.setdefault(k, v)
    fallback = source_ids[-1] if source_ids else None

    def stamp_for(item=None) -> dict:
        mid = getattr(item, "msg_id", "") if item is not None else ""
        return {"msg": mid if mid in source_ids else fallback, "date": day}

    stamp = stamp_for()

    if delta.goal.strip():
        mem["goal"] = delta.goal.strip()

    # Keyed lists: latest value wins for the same key (a corrected exam date replaces the old one).
    for field, items in (("student_facts", delta.student_facts), ("key_points", delta.key_points)):
        for it in items:
            if not it.key.strip() or not it.value.strip():
                continue
            existing = next((x for x in mem[field] if _norm(x["key"]) == _norm(it.key)), None)
            if existing:
                if _norm(existing["value"]) != _norm(it.value):
                    value = it.value.strip() if field == "student_facts" else it.value.strip()[:KEY_POINT_MAX_CHARS]
                    existing.update({"value": value, **stamp_for(it)})
            else:
                value = it.value.strip() if field == "student_facts" else it.value.strip()[:KEY_POINT_MAX_CHARS]
                mem[field].append({"key": it.key.strip(), "value": value, **stamp_for(it)})

    for t in delta.topics:
        if t.strip() and _norm(t) not in {_norm(x) for x in mem["topics"]}:
            mem["topics"].append(t.strip())

    for c in delta.checks:
        if not c.claim.strip():
            continue
        if any(_norm(x["claim"]) == _norm(c.claim) and x["verdict"] == c.verdict for x in mem["checks"]):
            continue
        who = c.by.strip()
        mem["checks"].append({"claim": c.claim.strip(), "verdict": c.verdict,
                              "correction": c.correction.strip(), "topic": c.topic.strip(),
                              **({"by": who} if who and _norm(who) != "student" else {}), **stamp_for(c)})

    closed = {_norm(r) for r in delta.resolved}
    mem["pending"] = [p for p in mem["pending"] if _norm(p["text"]) not in closed]
    for p in delta.pending:
        if p.strip() and _norm(p) not in {_norm(x["text"]) for x in mem["pending"]}:
            mem["pending"].append({"text": p.strip(), **stamp})

    if delta.narrative.strip():
        mem["narrative"] = delta.narrative.strip()

    # Caps: drop the oldest items, never the newest.
    for field, cap in CAPS.items():
        if len(mem[field]) > cap:
            mem[field] = mem[field][-cap:]
    return mem


def render_memory(mem: Optional[dict]) -> str:
    """The memory as a compact prompt block. Empty string when there is nothing to show."""
    if not mem:
        return ""
    lines: list[str] = []
    if mem.get("goal"):
        lines.append(f"Goal: {mem['goal']}")
    if mem.get("student_facts"):
        lines.append("About the student: " + "; ".join(f"{f['key']}: {f['value']}" for f in mem["student_facts"]))
    if mem.get("topics"):
        lines.append("Topics covered (in order): " + ", ".join(mem["topics"]))
    if mem.get("checks"):
        lines.append("Student's statements and answers that were checked:")
        for c in mem["checks"]:
            corr = f" -> {c['correction']}" if c.get("correction") else ""
            who = f" (said by {c['by']}, not the student)" if c.get("by") else ""
            lines.append(f"- {c['verdict'].upper()}{who}: \"{c['claim']}\"{corr} ({c.get('date') or ''})")
    if mem.get("key_points"):
        lines.append("Content given earlier that the student may refer back to:")
        for k in mem["key_points"]:
            lines.append(f"- {k['key']}: {k['value']}")
    if mem.get("pending"):
        lines.append("Open items: " + "; ".join(p["text"] for p in mem["pending"]))
    if mem.get("narrative"):
        lines.append(f"Summary: {mem['narrative']}")
    return "\n".join(lines)


def legacy_memory(summary: Optional[str]) -> Optional[dict]:
    """A thread from before this change has only the free-text summary: start from it."""
    if not summary:
        return None
    mem = empty_memory()
    mem["narrative"] = summary
    return mem


# ────────────────────────────────────────────────────────────────────
# Which turns are waiting to be folded in
# ────────────────────────────────────────────────────────────────────

def pending_turns(messages: list[BaseMessage], summarized_through_id: Optional[str]) -> list[list[BaseMessage]]:
    """Completed turns after the boundary (the boundary is the id of the last folded student message)."""
    turns = [t for t in split_turns(messages) if isinstance(t[0], HumanMessage)]
    if summarized_through_id:
        for i, t in enumerate(turns):
            if t[0].id == summarized_through_id:
                return turns[i + 1:]
    return turns


def should_update_memory(messages: list[BaseMessage], summarized_through_id: Optional[str]) -> bool:
    return len(pending_turns(messages, summarized_through_id)) >= MEMORY_EVERY_TURNS


# ────────────────────────────────────────────────────────────────────
# The update call
# ────────────────────────────────────────────────────────────────────

async def update_memory(llm, memory: Optional[dict], turns: list[list[BaseMessage]],
                        today: Optional[date] = None) -> tuple[Optional[dict], Optional[str], Optional[str]]:
    """Fold `turns` into `memory`. Returns (new_memory, new_boundary_id, error).

    On failure the memory and boundary are returned unchanged with the error text, so the same
    turns are retried on the next update instead of being skipped.
    """
    turns = turns[:MAX_TURNS_PER_UPDATE]
    if not turns:
        return memory, None, None
    day = (today or datetime.now(timezone.utc).date()).isoformat()
    prompt = MEMORY_PROMPT.format(
        today=day,
        existing=json.dumps({k: v for k, v in (memory or empty_memory()).items()
                             if k not in ("updated_at", "turns_folded")}, ensure_ascii=False),
        conversation=conversation_text(turns),
    )
    try:
        structured = llm.with_structured_output(MemoryDelta, method="json_schema")
        delta: MemoryDelta = await structured.ainvoke([SystemMessage(content=prompt)])
    except Exception as e:
        print(f"❌ Thread memory update FAILED ({type(e).__name__}): {e}")
        traceback.print_exc()
        return memory, None, f"{type(e).__name__}: {e}"

    last_id = turns[-1][0].id
    new_mem = merge_memory(memory, delta, source_ids=[t[0].id for t in turns], day=day)
    new_mem["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    new_mem["turns_folded"] = int((memory or {}).get("turns_folded") or 0) + len(turns)
    return new_mem, last_id, None
