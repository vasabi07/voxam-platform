"""What the chat agent sees of the conversation (docs/topics/chat_memory_and_fixes_plan.html, P1 + P2).

The checkpoint keeps every message of every turn: the user's message, each tool call, each tool
result, and the final answer. Sending all of that back to the model on every call meant the
16-message window held only about three search turns (one search turn is about six messages),
and tool results made up most of the tokens.

This module builds the model's view instead, without changing what is stored:

- Earlier turns are reduced to the conversation: the user's message (with any quoted text)
  and the agent's final answer. A one-line note records which tools that turn used and which
  pages it cited, so "which document was that from?" still has an answer.
- The current turn is sent in full, because the model needs its own tool results while it
  is answering.
- A tool call that never got a reply (the form tools end the turn without one) is answered
  with a short synthetic ToolMessage. Without it, OpenAI rejects every later request in the
  thread with a 400 ("tool_calls must be followed by tool messages").

Everything here is pure (no I/O) so it is unit-tested directly.
"""

from __future__ import annotations

import json
import re
from typing import Iterable, Optional

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

# Forms the agent can open. The tool call itself is the reply; the frontend renders the form.
UI_TOOL_LABELS = {
    "request_qp_form": "the create-a-question-paper form",
    "request_upload_ui": "the document upload form",
    "request_learn_form": "the start-a-learning-session form",
}
UI_TOOL_NAMES = set(UI_TOOL_LABELS)

# Tools whose call is not worth naming in the note (formatting rules only).
_QUIET_TOOLS = {"get_rules"}

# The agent ends answers with <!-- SOURCES: [...] -->. gpt-6-luna sometimes drops the closing -->,
# so the end of the text also closes the marker.
SOURCES_RE = re.compile(r"<!--\s*SOURCES:\s*(.*?)\s*(?:-->|$)", re.S)

HEALED_TOOL_REPLY = "Form shown to the user."
QUOTE_MAX_CHARS = 1000


# ────────────────────────────────────────────────────────────────────
# Small helpers
# ────────────────────────────────────────────────────────────────────

def strip_sources(text: str) -> tuple[str, list[dict]]:
    """Return (text without the sources marker, parsed sources list)."""
    if not text:
        return "", []
    sources: list[dict] = []
    m = SOURCES_RE.search(text)
    if m:
        raw = m.group(1).strip()
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                sources = [s for s in parsed if isinstance(s, dict)]
        except Exception:
            pass
        text = (text[: m.start()] + text[m.end():]).rstrip()
    return text, sources


def format_pages(sources: Iterable[dict]) -> str:
    """'chapter1 p.3-4, p.6; physics p.2' from a sources list (deduplicated, in order)."""
    by_doc: dict[str, list[str]] = {}
    for s in sources:
        doc = (s.get("doc_title") or "document").strip()
        page, end = s.get("page"), s.get("page_end")
        if page is None:
            continue
        label = f"p.{page}" if not end or end == page else f"p.{page}-{end}"
        pages = by_doc.setdefault(doc, [])
        if label not in pages:
            pages.append(label)
    return "; ".join(f"{doc} {', '.join(pages)}" for doc, pages in by_doc.items())


def get_quote(msg: BaseMessage) -> Optional[dict]:
    """The quote a user attached to a message (highlight-and-ask), if any."""
    q = (getattr(msg, "additional_kwargs", None) or {}).get("quote")
    if isinstance(q, dict) and (q.get("text") or "").strip():
        return q
    return None


def render_human(msg: BaseMessage) -> str:
    """The user's message as the model should read it, with the quoted text first."""
    content = msg.content if isinstance(msg.content, str) else str(msg.content)
    q = get_quote(msg)
    if not q:
        return content
    who = "your earlier answer" if q.get("role") == "assistant" else "the student's earlier message"
    text = " ".join(q["text"].split())[:QUOTE_MAX_CHARS]
    return f'[The student highlighted this part of {who}: "{text}"]\n{content}'


# ────────────────────────────────────────────────────────────────────
# Turns
# ────────────────────────────────────────────────────────────────────

def split_turns(messages: list[BaseMessage]) -> list[list[BaseMessage]]:
    """Group messages into turns; each turn starts at a HumanMessage.

    Messages before the first HumanMessage (rare: a credit-limit notice) form their own turn.
    """
    turns: list[list[BaseMessage]] = []
    for m in messages:
        if isinstance(m, HumanMessage) or not turns:
            turns.append([m])
        else:
            turns[-1].append(m)
    return turns


def final_answer(turn: list[BaseMessage]) -> Optional[AIMessage]:
    """The last AIMessage of the turn that has text, if any."""
    for m in reversed(turn):
        if isinstance(m, AIMessage) and isinstance(m.content, str) and m.content.strip():
            return m
    return None


def turn_tool_calls(turn: list[BaseMessage]) -> list[dict]:
    calls: list[dict] = []
    for m in turn:
        if isinstance(m, AIMessage):
            calls.extend(getattr(m, "tool_calls", None) or [])
    return calls


def turn_note(turn: list[BaseMessage]) -> str:
    """One line on what the turn did besides talking: searches run, pages cited, forms shown."""
    parts: list[str] = []
    for tc in turn_tool_calls(turn):
        name = tc.get("name", "")
        args = tc.get("args") or {}
        if name in _QUIET_TOOLS:
            continue
        if name in UI_TOOL_LABELS:
            parts.append(f"showed {UI_TOOL_LABELS[name]}")
            continue
        arg = args.get("query") or args.get("question") or args.get("chapter") or ""
        parts.append(f'{name}("{str(arg)[:80]}")' if arg else name)
    ans = final_answer(turn)
    if ans is not None:
        _, sources = strip_sources(ans.content)
        pages = format_pages(sources)
        if pages:
            parts.append(f"cited {pages}")
    # De-duplicate while keeping order (the agent often repeats a search).
    seen, uniq = set(), []
    for p in parts:
        if p not in seen:
            seen.add(p)
            uniq.append(p)
    return "; ".join(uniq)


def collapse_turn(turn: list[BaseMessage]) -> list[BaseMessage]:
    """An earlier turn as conversation only: the user's message and the agent's final answer."""
    out: list[BaseMessage] = []
    human = next((m for m in turn if isinstance(m, HumanMessage)), None)
    if human is not None:
        out.append(HumanMessage(content=render_human(human), id=human.id))
    ans = final_answer(turn)
    note = turn_note(turn)
    if ans is not None:
        text, _ = strip_sources(ans.content)
        if note:
            text = f"{text}\n\n[turn note: {note}]"
        out.append(AIMessage(content=text, id=ans.id))
    elif note:
        # A form-only turn (no text): say what happened instead of leaving a bare tool call.
        out.append(AIMessage(content=f"[turn note: {note}]"))
    return out


def heal_tool_calls(messages: list[BaseMessage]) -> list[BaseMessage]:
    """Add a ToolMessage for every tool call that has none, right after the calling message.

    OpenAI requires each assistant tool_call_id to be answered before the next assistant or
    user message. The form tools end the turn on purpose, so their calls are never answered.
    """
    answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    out: list[BaseMessage] = []
    for i, m in enumerate(messages):
        out.append(m)
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                tc_id = tc.get("id")
                if tc_id and tc_id not in answered:
                    reply = HEALED_TOOL_REPLY if tc.get("name") in UI_TOOL_NAMES else "No result."
                    out.append(ToolMessage(content=reply, tool_call_id=tc_id, name=tc.get("name")))
                    answered.add(tc_id)
    return out


def estimate_tokens(text: str) -> int:
    """Tokens in `text`, estimated as characters / 4.

    No tokenizer on purpose: loading one can download its vocabulary on first use, which would
    block the event loop that the voice agents share. On the chat answers in the eval the real
    ratio is 4.6 characters per token (3.2 for maths-heavy text), so this is close enough for
    a budget that is a soft limit."""
    return max(1, len(text) // 4)


def turn_tokens(turn: list[BaseMessage]) -> int:
    """Estimated tokens of an earlier turn as the model sees it (conversation only)."""
    return sum(estimate_tokens(m.content if isinstance(m.content, str) else str(m.content)) + 4
               for m in collapse_turn(turn))


def select_earlier_turns(earlier: list[list[BaseMessage]], max_turns: int, *, token_budget: int = 0,
                         min_turns: int = 2, anchor_turns: int = 0) -> list[list[BaseMessage]]:
    """Which earlier turns the model sees.

    token_budget 0: the last `max_turns` turns (the original rule).
    token_budget > 0: the newest turns that fit the budget, never fewer than `min_turns` and never
        more than `max_turns`. A few long answers shrink the window, many short ones widen it.
    anchor_turns > 0: the first turn shown only moves in steps of `anchor_turns`, so the start of
        the history stays the same for several turns in a row. A model API that caches the
        prompt prefix can then reuse it; a window that slides by one turn changes it every time.
    """
    n = len(earlier)
    if max_turns <= 0 or n == 0:
        return []
    if token_budget <= 0:
        return earlier[-max_turns:]
    start = max(0, n - max_turns)
    total = 0
    for i in range(n - 1, start - 1, -1):          # newest first
        total += turn_tokens(earlier[i])
        if total > token_budget and n - i > min_turns:
            start = i + 1
            break
    if anchor_turns > 1:
        start = -(-start // anchor_turns) * anchor_turns      # round up to a multiple
    start = min(start, max(0, n - min_turns))                 # rounding must not drop below the minimum
    return earlier[start:]


def build_llm_history_parts(messages: list[BaseMessage], max_turns: int, *, token_budget: int = 0,
                            min_turns: int = 2, anchor_turns: int = 0) -> tuple[list[BaseMessage], list[BaseMessage]]:
    """(earlier turns as conversation only, the current turn in full with unanswered tool calls healed)."""
    turns = split_turns(messages)
    if not turns:
        return [], []
    *earlier, current = turns
    view: list[BaseMessage] = []
    for t in select_earlier_turns(earlier, max_turns, token_budget=token_budget,
                                  min_turns=min_turns, anchor_turns=anchor_turns):
        view.extend(collapse_turn(t))

    cur: list[BaseMessage] = []
    for m in current:
        if isinstance(m, HumanMessage):
            cur.append(HumanMessage(content=render_human(m), id=m.id))
        else:
            cur.append(m)
    return view, heal_tool_calls(cur)


def build_llm_history(messages: list[BaseMessage], max_turns: int, *, token_budget: int = 0,
                      min_turns: int = 2, anchor_turns: int = 0) -> list[BaseMessage]:
    """The messages to send to the model: the chosen earlier turns as conversation only,
    then the current turn in full (with unanswered tool calls healed)."""
    earlier, current = build_llm_history_parts(messages, max_turns, token_budget=token_budget,
                                               min_turns=min_turns, anchor_turns=anchor_turns)
    return earlier + current


def conversation_text(turns: list[list[BaseMessage]], answer_chars: int = 2500) -> str:
    """Plain transcript of whole turns for the memory update (no tool traffic, no markers)."""
    lines: list[str] = []
    for t in turns:
        for m in collapse_turn(t):
            if isinstance(m, HumanMessage):
                lines.append(f"[{m.id or ''}] Student: {m.content}")
            else:
                lines.append(f"Assistant: {m.content[:answer_chars]}")
    return "\n".join(lines)
