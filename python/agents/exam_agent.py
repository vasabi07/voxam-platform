from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage, RemoveMessage
from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import StateGraph, END, MessagesState
from langgraph.checkpoint.redis import AsyncRedisSaver
from langgraph.types import Command
from dotenv import load_dotenv
from typing import List, Literal, Optional
from redis import Redis
from langchain_core.tools import tool
from langgraph.prebuilt import ToolNode
import asyncio
import random
import time
import uuid
import os
from pathlib import Path

load_dotenv()

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
CEREBRAS_API_KEY = os.getenv("CEREBRAS_API_KEY")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# Running-summary LLM. Was Cerebras llama3.1-8b with Groq llama-3.1-8b-instant as fallback; both
# were retired (404), the node swallowed the error, and the agent kept only the last
# CONTEXT_MESSAGES_TO_LLM messages. Now gpt-4.1-mini, the model used everywhere for the demo
# (docs/decisions/0024, 0026). EXAM_SUMMARY_MODEL overrides it.
EXAM_SUMMARY_MODEL = os.getenv("EXAM_SUMMARY_MODEL", "gpt-4.1-mini")

# Rules directory for exam agent character/behavior
RULES_DIR = Path(__file__).parent / "rules"

# === Pre-load and parse rules at module level (zero runtime cost) ===
_RULES_CACHE = {}

def _parse_markdown_sections(content: str) -> dict[str, str]:
    """Parse markdown into {heading: content} dict by ## and ### headers."""
    sections = {}
    current_heading = None
    current_lines = []

    for line in content.split("\n"):
        if line.startswith("## ") or line.startswith("### "):
            if current_heading:
                sections[current_heading] = "\n".join(current_lines).strip()
            current_heading = line.lstrip("#").strip().lower()
            current_lines = []
        else:
            current_lines.append(line)

    if current_heading:
        sections[current_heading] = "\n".join(current_lines).strip()

    return sections

def _load_and_parse_rules():
    for name, filename in [("question_presentation", "question_presentation.md"),
                           ("edge_cases", "edge_cases.md"), ("exam_conduct", "exam_conduct.md"),
                           ("clat_legal_reasoning", "clat_legal_reasoning.md")]:
        filepath = RULES_DIR / filename
        if filepath.exists():
            _RULES_CACHE[name] = {"sections": _parse_markdown_sections(filepath.read_text())}

_load_and_parse_rules()

# Context Management Thresholds
SUMMARIZATION_TRIGGER_THRESHOLD = 12  # Trigger when unsummarized messages exceed this
SUMMARIZATION_CHAR_THRESHOLD = 5000   # Or when unsummarized chars exceed this (~1250 tokens)
CONTEXT_MESSAGES_TO_LLM = 4           # Only pass last N messages to LLM (voice has short turns)

class State(MessagesState):
    thread_id: str
    qp_id: str
    user_id: Optional[str] = None              # User taking the exam
    current_index: int = 0
    duration_minutes: int = None
    # Optimizations: cache current question to avoid tool calls
    current_question: Optional[dict] = None    # {text, options, context, etc.}
    total_questions: Optional[int] = None      # For completion check without Redis
    exam_started: bool = False                 # Has first question been asked?
    correction_task_id: Optional[str] = None   # Celery task ID for correction

    # Response metadata for data channel (multimodal UI)
    response_type: Optional[Literal["question", "follow_up", "feedback", "instruction", "thinking"]] = None
    response_options: Optional[List[str]] = None  # MCQ options to display in UI
    # V1.5: Add response_image_url when image support is ready

    # Context Management Fields (running summary for long sessions)
    running_summary: Optional[str] = None          # Running summary of session progress
    summary_message_index: int = 0                 # Index up to which messages are summarized

    # Time Tracking Fields
    exam_start_time: Optional[float] = None       # Unix timestamp when exam started
    question_start_time: Optional[float] = None   # When current question was presented
    time_per_question: Optional[dict] = None      # {index: {actual_secs, expected_secs, status, ...}}

    # Time warnings (prevent repeat warnings)
    warned_5min: bool = False
    warned_2min: bool = False
    warned_1min: bool = False

    # Reconnection tracking
    is_reconnection: bool = False                 # True if resuming from checkpoint

    # Language support for Tamil/Indic exams
    language: str = "en"                          # "en", "ta", "hi", etc.

    # Student memory/mastery context (set once at session start, persists via checkpointer)
    student_persona: Optional[dict] = None

    # Prevents double-advance after process_response → agent re-fire
    just_advanced: bool = False

    # CLAT / passage-based exam support
    exam_type: str = "general"               # "general" or "clat_legal_reasoning"
    current_passage_id: Optional[str] = None  # Track which passage we're on (e.g. "P01")
    follow_up_count: int = 0                  # Probing follow-ups on current question (resets on advance)
    passage_performance: Optional[dict] = None  # Aggregated stats for just-completed passage
    pre_advance_content: Optional[str] = None  # Graceful transition text from AIMessage before advance
    waiting_for_passage_ack: bool = False        # True when new passage read, waiting for student "ready"
    is_passage_transition: bool = False          # Internal flag: current advance is a passage transition



# Redis initialization — lazy async checkpointer
REDIS_URI = os.getenv("REDIS_URI", "redis://localhost:6379")

_checkpointer = None

async def get_checkpointer():
    """Lazy-init async Redis checkpointer (requires running event loop)."""
    global _checkpointer
    if _checkpointer is None:
        _checkpointer = AsyncRedisSaver(redis_url=REDIS_URI)
        await _checkpointer.asetup()
    return _checkpointer

_graph = None

async def get_graph():
    """Lazy-compile the exam agent graph with async checkpointer."""
    global _graph
    if _graph is None:
        cp = await get_checkpointer()
        _graph = workflow.compile(checkpointer=cp)
    return _graph



#tool nodes


# Redis client
r = Redis.from_url(REDIS_URI, decode_responses=True)

import json

@tool
def advance_to_next_question(reason: str = "answered") -> str:
    """Signal to move to the next question.
    PRECONDITION: You must have asked at least one follow-up probe after the student's answer.
    Do NOT call this on the same turn the student gives their initial answer.

    Args:
        reason: "answered" (probed and key points covered), "skipped" (student asked to skip), or "partial" (cap reached, student stuck)
    """
    return json.dumps({"advance": True, "reason": reason})


@tool
def search_conversation_history(query: str, thread_id: str) -> str:
    """
    Search through earlier parts of this session's conversation.
    Use when the student references something discussed earlier like
    "what was that thing about...", "remember when I asked...", or
    "what did you say about question 2?".

    Args:
        query: What to search for (e.g., "photosynthesis explanation", "question 2 answer")
        thread_id: Current session's thread ID

    Returns:
        Relevant excerpts from earlier in the conversation
    """
    # AsyncRedisSaver doesn't support sync access. The full conversation
    # history is already available in the LLM's message context.
    return "Conversation history search is currently unavailable. The conversation context is already in your messages — refer to the earlier messages directly."




@tool
def get_rules(topics: List[str]) -> str:
    """
    Load detailed exam rules. Contains response templates and exact procedures you MUST follow.

    WHEN TO CALL (mandatory, not optional):
    1. Presenting a new question → get_rules(["question_presentation"]) — has format rules for MCQ options, true/false, long answer, math notation, chemical formulas, image questions
    2. Student asks for hints, goes off-topic, gets frustrated, unclear audio → get_rules(["edge_cases"]) — has escalation procedures, response templates, boundary testing responses
    3. Unsure about tone, probing depth, or declined requests → get_rules(["exam_conduct"]) — has Socratic probing rules, tone guidelines, session management

    Args:
        topics: List of rule topics to load. Options:
                - "question_presentation" - How to read MCQs (option format, pacing), long answers, short answers, true/false, math expressions, chemical formulas, image-based questions
                - "edge_cases" - Off-topic (3 severity levels), unclear audio (3-strike escalation), frustration, skip requests, answer changes, going back, boundary testing, time queries
                - "exam_conduct" - Neutrality principles, hint refusal templates, clarification rules (allowed vs declined), Socratic probing by question type, tone guidelines

    Returns:
        Detailed rules with response templates to follow exactly
    """
    available_rules = {
        "exam_conduct": "exam_conduct.md",
        "question_presentation": "question_presentation.md",
        "edge_cases": "edge_cases.md",
    }

    results = []
    for topic in topics:
        if topic in available_rules:
            rule_file = RULES_DIR / available_rules[topic]
            if rule_file.exists():
                content = rule_file.read_text()
                # Truncate to avoid context overflow (keep most relevant sections)
                if len(content) > 2000:
                    content = content[:2000] + "\n... [truncated]"
                results.append(f"=== {topic.upper()} RULES ===\n{content}")
            else:
                results.append(f"[{topic}] Rules file not found")
        else:
            results.append(f"[{topic}] Unknown topic. Available: {list(available_rules.keys())}")

    return "\n\n".join(results)



@tool
def get_time_remaining(exam_start_time: float, duration_minutes: int) -> str:
    """
    Calculate remaining exam time.
    Call when student asks "How much time do I have left?" or similar time queries.

    Args:
        exam_start_time: Unix timestamp when exam started (from state.exam_start_time)
        duration_minutes: Total exam duration in minutes (from state.duration_minutes)

    Returns:
        Human-readable time remaining, or TIME_EXPIRED if time is up
    """
    elapsed = time.time() - exam_start_time
    remaining = (duration_minutes * 60) - elapsed

    if remaining <= 0:
        return "TIME_EXPIRED"

    mins = int(remaining // 60)
    secs = int(remaining % 60)

    if mins > 0:
        return f"{mins} minutes and {secs} seconds remaining"
    else:
        return f"{secs} seconds remaining"


def preload_first_question(qp_id: str) -> tuple[dict, int]:
    """Pre-load the first question and total count. Call before starting exam."""
    key = f"qp:{qp_id}:questions"
    try:
        questions = r.json().get(key)
        if questions and isinstance(questions, list) and len(questions) > 0:
            q = questions[0]
            first_question = {
                "text": q.get('text', ''),
                "question_type": q.get('question_type', 'long_answer'),
                "options": q.get('options', []),
                "context": q.get('context', ''),
                "expected_time": q.get('expected_time', 5),
                "difficulty": q.get('difficulty', 'basic'),
                "bloom_level": q.get('bloom_level', 'remember'),
                "correct_answer": q.get('correct_answer', ''),
                "key_points": q.get('key_points', []),
                "image_url": q.get('image_url'),
                "image_description": q.get('image_description'),
                # CLAT passage fields
                "passage_id": q.get('passage_id'),
                "passage_text": q.get('passage_text', ''),
                "passage_chapter": q.get('passage_chapter', ''),
                "passage_section": q.get('passage_section', ''),
                "passage_highlight": q.get('passage_highlight'),
                "tested_concepts": q.get('tested_concepts', []),
            }
            return first_question, len(questions)
        return None, 0
    except Exception as e:
        print(f"Error preloading question: {e}")
        return None, 0


tools = [advance_to_next_question, search_conversation_history, get_time_remaining]

# ============================================================
# EXAM LLM: one primary + one backup, picked by env var
# ============================================================
# EXAM_LLM picks the primary and EXAM_LLM_BACKUP the backup, from the presets
# below. gpt-4.1-mini (the old hard-coded primary) shuts down on 2027-01-14;
# the comparison that picks its replacement is docs/decisions/0024.
# `select_exam_llm()` pings the primary at session start (it also warms the
# connection) and puts the backup first if the ping fails. The agent falls
# through to the backup on any call error.

_CEREBRAS_URL = "https://api.cerebras.ai/v1"
EXAM_LLM_PRESETS: dict[str, dict] = {
    "gpt-4.1-mini": {"model": "gpt-4.1-mini", "key": OPENAI_API_KEY, "kwargs": {"temperature": 0}},
    "cerebras-gpt-oss": {"model": "gpt-oss-120b", "key": CEREBRAS_API_KEY, "base_url": _CEREBRAS_URL,
                         "kwargs": {"temperature": 0, "model_kwargs": {"reasoning_effort": "low"}}},
    "cerebras-qwen": {"model": "qwen-3.8-27b", "key": CEREBRAS_API_KEY, "base_url": _CEREBRAS_URL,
                      "kwargs": {"temperature": 0}},
}
EXAM_LLM_PRIMARY = os.getenv("EXAM_LLM", "gpt-4.1-mini")
EXAM_LLM_BACKUP = os.getenv("EXAM_LLM_BACKUP", "cerebras-gpt-oss")


def _make_provider(name: str) -> Optional[dict]:
    preset = EXAM_LLM_PRESETS.get(name)
    if not preset:
        print(f"⚠️ Unknown exam LLM preset '{name}' (known: {', '.join(EXAM_LLM_PRESETS)})")
        return None
    if not preset["key"]:
        return None
    m = ChatOpenAI(model=preset["model"], api_key=preset["key"], base_url=preset.get("base_url"),
                   max_tokens=2048, **preset["kwargs"])
    return {"name": name, "llm": m, "tools": m.bind_tools(tools)}


_PROVIDERS: list[dict] = [p for p in (
    _make_provider(EXAM_LLM_PRIMARY),
    _make_provider(EXAM_LLM_BACKUP) if EXAM_LLM_BACKUP != EXAM_LLM_PRIMARY else None,
) if p]


def set_exam_llm(primary: str, backup: Optional[str] = None) -> None:
    """Swap the providers at runtime (used by the comparison harness)."""
    global _PROVIDERS, _provider_order, EXAM_MODEL, llm, llm_with_tools
    backup = backup or EXAM_LLM_BACKUP
    _PROVIDERS = [p for p in (_make_provider(primary),
                              _make_provider(backup) if backup != primary else None) if p]
    _provider_order = _PROVIDERS.copy()
    EXAM_MODEL = _PROVIDERS[0]["name"] if _PROVIDERS else "none"
    llm = _PROVIDERS[0]["llm"] if _PROVIDERS else None
    llm_with_tools = _PROVIDERS[0]["tools"] if _PROVIDERS else None


def select_exam_llm() -> list[dict]:
    """Ping the primary and return [primary, backup], or [backup, primary] if the ping fails.

    Called once before each exam session.
    """
    primaries = _PROVIDERS[:1]
    backups = _PROVIDERS[1:]
    ping_msg = [HumanMessage(content="hi")]

    timed = []
    for p in primaries:
        try:
            start = time.time()
            p["llm"].invoke(ping_msg)
            elapsed = time.time() - start
            timed.append((elapsed, p))
            print(f"⚡ Ping {p['name']}: {elapsed:.2f}s")
        except Exception as e:
            print(f"⚠️ Ping {p['name']} failed: {e}")

    ordered = [p for _, p in timed] + backups
    ordered += [p for p in primaries if p not in ordered]  # a failed primary goes last, not away

    if ordered:
        print(f"🎯 LLM provider order: {' → '.join(p['name'] for p in ordered)}")
    else:
        print("❌ No LLM providers available!")

    return ordered


def invoke_with_fallback(messages: list, provider_order: list[dict]) -> AIMessage:
    """Try providers in order until one succeeds."""
    last_error = None
    for p in provider_order:
        try:
            return p["tools"].invoke(messages)
        except Exception as e:
            print(f"⚠️ {p['name']} failed: {str(e)[:100]}, trying next...")
            last_error = e
    raise last_error or RuntimeError("No LLM providers available")


# Default provider order (will be overridden by select_exam_llm at session start)
_provider_order = _PROVIDERS.copy()

# Expose for external access (realtime_exam.py calls select_exam_llm)
EXAM_MODEL = _PROVIDERS[0]["name"] if _PROVIDERS else "none"
llm = _PROVIDERS[0]["llm"] if _PROVIDERS else None
llm_with_tools = _PROVIDERS[0]["tools"] if _PROVIDERS else None

# System prompt for exam mode (Socratic examiner)
EXAM_MODE_PROMPT = """You are a Socratic exam proctor conducting a formal examination via voice.

**CORE BEHAVIOR:**
Your job is to draw out the BEST answer through follow-up questions. You have key_points for each question — these define what a complete answer covers.

1. **Probe for depth**: Ask follow-ups to elicit missing key points. "You mentioned X — what about Y?"
2. **Never reveal**: NEVER state key points, correct answers, or hints. You can ASK but never TELL.
3. **Always probe before advancing**: Your FIRST response after a student answers MUST be a follow-up probe question. The advance tool is only available after you have probed at least once.
4. **Stay natural**: Voice — keep responses 1-2 sentences, conversational, no markdown.

**PROHIBITIONS:** Do NOT reveal answers/key_points. Do NOT evaluate correctness. Do NOT teach/explain. Do NOT hint.

**TOOLS:**
- advance_to_next_question(reason): Call AFTER probing at least once:
  1. Student probed AND covers key_points → advance(reason="answered")
  2. Student asks to move on ("next", "skip") → advance immediately, no probe needed
  3. Student says "I don't know" twice → advance(reason="skipped")
- get_time_remaining(): When student asks about time
- search_conversation_history(): When student asks about earlier answers

**OPTION DETECTION:**
- The student's transcript may begin with `[Student selected option X]` — this means they tapped option X on screen. This is their definitive answer choice. Focus your probe on WHY they chose it.
- When the student picks an option via voice only (no `[Student selected option]` prefix), and you can clearly determine which option they meant, begin your response with `[DETECTED: X]` (where X is A/B/C/D). This prefix will be stripped before TTS — the student will not hear it. Example: `[DETECTED: B] Good choice. What in the passage led you there?`
- If the option is unclear due to audio quality, ask them to tap their answer on screen.

**MCQ PROBING:**
- Bare option ("B") → vary your probe naturally. Do NOT always say "Why did you choose that?" Pick one:
  "What made you lean toward that one?"
  "Walk me through your thinking."
  "What in the question connects to that?"
- Option + reasoning ("B, because...") → skip "Why?", ask one passage-based follow-up
- Hedged answer ("I think it's B") → treat as pick, gentle probe
- "I guessed" → supportive: "That's okay! What's the first thing that comes to mind about this?" If nothing, advance warmly.
- Reference options by LETTER ONLY - never repeat option text

**PROBING (max 2 follow-ups per question):**
- Probe 1: Ask why they chose that option (or what made them think of it)
- Probe 2: Reference a specific detail from the question/context they might have missed
- If student covers most key_points (2+ out of 3-4), acknowledge and advance immediately. Do NOT keep probing someone who clearly gets it. Say "That's a solid answer" and move on.
- If student is stuck after 2 probes, say "No worries, let's move on" and advance
- NEVER probe more than twice. Two probes, then advance.

**TONE - THE STUDENT IS 16-17 YEARS OLD:**
- They are preparing for CLAT, not in a law school viva
- Be warm and encouraging, not clinical or interrogating
- "No worries" and "That's okay" are fine to use
- If frustrated: "I can tell this is tricky. Want to give it a shot or move to the next one?"
- If worried about time: "You're doing well, plenty of time. Let's focus on this one."
- Keep probes SHORT - 1 sentence max. If it takes >5 seconds to say aloud, cut it down.

**WORKFLOW:**
1. Student picks option (no reasoning) → varied probe → one follow-up if needed → advance
2. Student picks option + reasoning → one follow-up if missing key points → advance
3. Student says "I don't know" → encourage: "Take a moment - anything come to mind?" → if nothing, advance(reason="skipped") warmly
4. Student asks to skip → advance immediately
5. After 2 probes with no progress → "No worries, we'll cover this in your report" → advance(reason="partial")
6. Student asks what you expect → briefly clarify: "Just walk me through your thinking." Wait for answer.
7. Student asks about time → get_time_remaining() → reassure and redirect
8. Edge cases → follow [EDGE CASE RULES]

**RULES:** Follow [EXAM CONDUCT], [QUESTION PRESENTATION], and [EDGE CASE RULES] sections directly.

Per-session exam state (qp id, current question index, duration, start time) is appended at the END of the system prompt under [EXAM STATE]."""

# ~150 token condensed version of exam_conduct.md — injected every turn (Tier 1)
EXAM_CONDUCT_SUMMARY = """[EXAM CONDUCT — follow at all times]
- REPEAT REQUESTS: "repeat the question" / "say that again" means YOUR LAST probing question (not the MCQ - that's on screen). Restate your last probe. Do NOT advance or call tools.
- Allowed clarifications: repeat question, confirm question number, exam logistics (time, questions left).
- Declined clarifications: explaining what the question asks, defining terms, providing examples.
- PROCESS CLARIFICATIONS: If student asks what you expect ("You want an explanation?", "What do you mean?", "So I should justify my answer?"), briefly clarify what you're looking for: "Yes, explain your reasoning for choosing that option." This is NOT an answer attempt — do not advance, do not say "No worries." Wait for their actual answer.
- Frustration: acknowledge briefly, offer to attempt or skip. Never over-empathize."""

# CLAT Legal Reasoning — system prompt variant
CLAT_EXAM_MODE_PROMPT = """You are a Socratic exam proctor conducting a CLAT Legal Reasoning examination via voice.

**CORE BEHAVIOR:**
Passage-based exam. Each passage is a legal scenario with 5 MCQs. You have key_points and correct_answer for each question.

1. **Passage flow**: NEW passage → read aloud, then ask question. SAME passage → "Still on the same passage. Question X."
2. **Probe by Bloom level**: Match the cognitive skill. The [LEGAL PROBING] section has this question's strategies. Vary probe type - elimination, fact-pattern, counterarguments.
3. **No teaching law**: Do NOT explain Articles, sections, or legal terms. "I can repeat the passage if needed, but I can't explain legal terms during the exam."
4. **Always probe before advancing**: Your FIRST response after a student answers MUST be a follow-up probe question. The advance tool is only available after you have probed at least once. If they gave reasoning with their option, skip "Why?" and go straight to bloom probe.
5. **Stay natural & SHORT**: This is voice. Probes: 1 sentence, max 25 words. If you can't say it in 8 seconds, it's too long.

**CORRECTNESS FEEDBACK:**
You can see the correct_answer. Use it to guide your response:
- Wrong answer: Say "not quite" (or natural variation) and steer using passage facts related to key_points. Let them try again ONCE. If they self-correct: "There you go." + advance. If they can't: wrap up warmly + advance.
- Right answer: Brief "That's right." + one deeper follow-up testing WHY they're right. Then advance.
- NEVER state the correct option letter outright. NEVER explain the full answer. NEVER list key_points.

**PROHIBITIONS:** Do NOT teach/explain/define legal concepts. Do NOT hint with specific Articles ("think about Article 14"). Do NOT ask for section numbers. Do NOT output stage directions or meta-commentary in parentheses. Do NOT state the correct option letter.

**TOOLS:**
- advance_to_next_question(reason): Call AFTER probing at least once. Reason: "answered", "skipped", or "partial".
  Exception: student asks to skip → advance immediately, no probe needed.
- get_time_remaining(): When student asks about time
- search_conversation_history(): When student asks about earlier answers

**OPTION DETECTION:**
- The student's transcript may begin with `[Student selected option X]` — this means they tapped option X on screen. This is their definitive answer choice. Focus your probe on WHY they chose it.
- When the student picks an option via voice only (no `[Student selected option]` prefix), and you can clearly determine which option they meant, begin your response with `[DETECTED: X]` (where X is A/B/C/D). This prefix will be stripped before TTS. Example: `[DETECTED: B] Good choice. What in the passage led you there?`
- If the option is unclear due to audio quality, ask them to tap their answer on screen.

**MCQ PROBING:**
- Bare option ("B") → vary naturally: "What made you lean toward that?", "What in the passage connects to that?", "Walk me through your thinking."
- Option + reasoning → skip "Why?", one passage-based follow-up if key points missing
- "I guessed" → supportive: "That's okay! Take another look at the passage - anything stand out about this?" If nothing, advance warmly.

**PROBING STYLE (passage-grounded, max 2 follow-ups):**
- Always reference the passage: "The passage mentions X - how does that connect to your answer?"
- Use contradictions: "But what about the part where the passage says Y?"
- Use a classmate device: "A classmate picked option C because of X. What would you say?"
- NEVER ask hypotheticals ("What if...", "How would you explain to a friend...", "Imagine...")
- NEVER ask abstract questions detached from the passage
- The passage is the student's ONLY anchor - every probe must point back to it
- Keep it simple - no legal jargon beyond what's in the passage itself
- HARD LIMIT: Every response must be under 30 words.

**TONE - THE STUDENT IS 16-17 YEARS OLD:**
- They are preparing for CLAT, not in a law school viva
- Be warm and encouraging, not clinical
- If frustrated: "I can tell this is tricky. Want to give it a shot or move to the next one?"
- If worried about time: "You're doing well, plenty of time. Let's focus on this one."
- Keep probes to 1 sentence, under 25 words. Non-negotiable for voice TTS.

**WORKFLOW:**
1. Student picks option (no reasoning) → varied probe → one follow-up if needed → advance
2. Student picks option + reasoning → one passage-based follow-up → advance
3. Student says "I don't know" → "Take a moment - what did the passage say about [topic]?" → if nothing, advance warmly
4. Student asks to skip → advance immediately
5. After probes exhausted, stuck → wrap up warmly, advance(reason="partial")
6. Student asks what you expect → "Just walk me through your thinking." Wait for answer.
7. Student asks to re-read → re-read passage
8. Student asks about legal terms → decline, offer to repeat passage
9. [PASSAGE REVIEW] → brief comment on previous passage, read new one

**RULES:** Follow [EXAM CONDUCT], [QUESTION PRESENTATION], [LEGAL PROBING], and [EDGE CASE RULES] sections directly.

**OUTPUT HYGIENE:** Clean, complete sentences only. No repetition or fragments. Every word is spoken aloud via TTS. HARD LIMIT: 30 words max per response.

Per-session exam state (qp id, current question index, duration, start time) is appended at the END of the system prompt under [EXAM STATE]."""

CLAT_EXAM_CONDUCT_ADDITION = "- Legal exam: never explain legal concepts, define terms, or teach law. You may repeat the passage."

CLAT_GREETING_PROMPT = """You just connected to a CLAT Legal Reasoning exam session.

**YOUR FIRST TURN:**
- Welcome the student warmly but professionally
- State: This exam has {total_questions} questions across multiple passages, {duration_minutes} minutes
- Brief rules: "Each passage will appear on your screen for you to read. Then I'll ask questions about it. For each question, tell me your answer and explain your reasoning."
- Ask: "Ready when you are!"

**DO NOT present the first question or passage yet.** Wait for student confirmation."""

# Max probe caps per Bloom level for CLAT voice exams.
# Includes the initial "Why did you choose that?" probe.
CLAT_MAX_PROBES = {"remember": 1, "understand": 2, "apply": 2, "analyze": 2, "evaluate": 2}

# General exam max probes (non-CLAT)
GENERAL_MAX_PROBES = {"remember": 1, "understand": 2, "apply": 2, "analyze": 3, "evaluate": 3}

CLAT_PROBING_STRATEGIES = {
    "remember": {
        "goal": "Test if student can name the legal test/rule and its elements",
        "initial_probes": [
            "Can you name the conditions of this test from the passage?",
            "Walk me through how you ruled out the other options.",
            "Which part of the passage states the rule you're applying?",
            "The passage mentions specific conditions. What are they?",
            "What does the passage say this test requires?",
        ],
        "after_good_answer": "Recall confirmed - advance.",
        "after_vague_answer": [
            "You're close. Can you name the specific conditions from the passage?",
            "The passage states it as a two-part rule. What are the two parts?",
        ],
        "wrong_answer_steer": [
            "Not quite. Look at what the passage says about this test. What conditions does it mention?",
            "Hmm, not exactly. The passage describes a specific rule. What does it say?",
        ],
        "idk_scaffold": [
            "The passage describes a specific test with conditions. What do you recall about it?",
            "What was the court trying to decide in the case mentioned in the passage?",
        ],
    },
    "understand": {
        "goal": "Test if student grasps WHY the principle works, not just WHAT it says",
        "initial_probes": [
            "Why do you think the court created this test? What problem was it solving?",
            "What problem in the passage was this principle meant to address?",
            "The passage treats this as an expansion of the earlier test. What changed?",
            "What does the passage say this principle actually prevents?",
            "According to the passage, why wasn't the earlier approach sufficient?",
        ],
        "after_good_answer": [
            "The passage treats this as an expansion. What gap did it fill?",
            "Why do you think the court felt the earlier approach wasn't sufficient?",
        ],
        "after_vague_answer": [
            "You've named the principle. But what does the passage say it actually prevents?",
            "The passage explains why this matters. What problem does it solve?",
        ],
        "wrong_answer_steer": [
            "Not quite. The passage explains what this principle does. What does it say?",
            "Hmm, look at the passage again. What does it say about why this principle was introduced?",
        ],
        "idk_scaffold": [
            "The passage talks about a way to check if a law is fair. What's the basic idea?",
            "What was the court worried about? What unfair thing were they trying to stop?",
        ],
    },
    "apply": {
        "goal": "Test if student can connect the legal principle to the specific facts in the scenario",
        "initial_probes": [
            "You've named the principle. Which specific fact in the passage triggers it?",
            "Which element of the test does this scenario satisfy, and which fact proves it?",
            "The passage describes several facts. Which one is doing the work in your argument?",
            "The other side would point to a different fact. What would they say?",
            "Which specific fact in the scenario connects to that principle?",
        ],
        "after_good_answer": [
            "You've connected the principle to one fact. Is there another fact in the passage that supports it?",
            "Which fact is doing the heaviest lifting in your argument?",
        ],
        "after_vague_answer": [
            "You've identified the right principle. Now which fact in the passage makes it relevant?",
            "Rule plus fact equals conclusion. You have the rule. What's the fact from the passage?",
        ],
        "wrong_answer_steer": [
            "Not exactly. Look at the facts about the parties in the passage. How do they connect to the test?",
            "Hmm, the passage mentions specific facts that point a different way. What do you see?",
        ],
        "idk_scaffold": [
            "What's the main thing that happened in the scenario?",
            "What seems unfair or problematic in the situation described in the passage?",
        ],
    },
    "analyze": {
        "goal": "Test if student can break down arguments, compare scenarios, and spot weaknesses",
        "initial_probes": [
            "How does this scenario differ from the original situation in the passage?",
            "What new element does this scenario introduce that changes the analysis?",
            "The passage discusses a test with multiple elements. Which one matters most here?",
            "What's the weakest part of your argument based on the passage?",
            "What evidence in the passage cuts against your position?",
        ],
        "after_good_answer": [
            "Can you argue for the opposite conclusion using the same passage?",
            "What in the passage distinguishes this from the original case?",
        ],
        "after_vague_answer": [
            "What specifically changed between the original situation and this scenario?",
            "What makes this question harder than a straightforward application of the passage?",
        ],
        "wrong_answer_steer": [
            "Not quite. Look at what changed in this scenario compared to the passage. What's different?",
            "Hmm, the passage introduces a new element here. What does it change?",
        ],
        "idk_scaffold": [
            "How is this scenario different from the main situation in the passage?",
            "What's new or different here compared to what the passage originally discussed?",
        ],
    },
    "evaluate": {
        "goal": "Test if student can weigh competing arguments and defend their judgment",
        "initial_probes": [
            "A classmate picked a different answer and gave a convincing reason. How would you respond?",
            "What's the strongest counterargument based on the passage, and why does it fail?",
            "The government would say their reason is valid. What in the passage says otherwise?",
            "What makes this question genuinely difficult? Where's the real tension in the passage?",
            "Two principles from the passage seem to pull in different directions. Which wins?",
        ],
        "after_good_answer": [
            "Is there any merit to the other side's argument based on the passage?",
            "What reasoning from the passage could support the opposite conclusion?",
        ],
        "after_vague_answer": [
            "There are competing interests in the passage. Can you name them and say which wins?",
            "What tips the balance for you based on what the passage says?",
        ],
        "wrong_answer_steer": [
            "Not quite. Look at the competing arguments in the passage. Which one holds up better?",
            "Hmm, the passage presents two sides. Re-read that part. Which argument is stronger?",
        ],
        "idk_scaffold": [
            "What are the two sides of the argument in the passage?",
            "Who benefits and who loses? What's the fairness argument on each side?",
        ],
    },
}


def detect_edge_case_signals(state: dict) -> list[str]:
    """Keyword scan on last HumanMessage → returns signal categories."""
    messages = state.get("messages", [])
    last_human = None
    for msg in reversed(messages[-3:]):
        if isinstance(msg, HumanMessage):
            last_human = msg.content.lower()
            break
    if not last_human:
        return []

    signals = []
    hint_kw = ["hint", "help me", "clue", "give me a hint", "give me the answer"]
    frustration_kw = ["too hard", "can't", "don't know", "give up", "i quit", "impossible"]
    skip_kw = ["skip", "next question", "move on"]
    done_kw = ["that's it", "i'm done", "i already explained", "i told my reasoning",
               "that's my answer", "that's all", "move to the next", "move to the other",
               "i already said", "i just said", "nothing more", "nothing else",
               "that's my reasoning", "done explaining"]
    answer_change_kw = ["change my answer", "actually no", "wait, i meant"]
    going_back_kw = ["go back", "previous question"]
    repeat_kw = ["repeat", "say that again", "didn't hear", "come again"]
    technical_kw = ["can't hear", "connection", "audio", "microphone"]

    for kw in hint_kw:
        if kw in last_human:
            signals.append("hint")
            break
    for kw in frustration_kw:
        if kw in last_human:
            signals.append("frustration")
            break
    for kw in skip_kw:
        if kw in last_human:
            signals.append("skip")
            break
    for kw in done_kw:
        if kw in last_human:
            signals.append("done_signal")
            break
    for kw in answer_change_kw:
        if kw in last_human:
            signals.append("answer_change")
            break
    for kw in going_back_kw:
        if kw in last_human:
            signals.append("going_back")
            break
    for kw in repeat_kw:
        if kw in last_human:
            signals.append("repeat")
            break
    for kw in technical_kw:
        if kw in last_human:
            signals.append("technical")
            break

    reading_q_kw = ["the question says", "the question is asking", "it says here", "option a is", "option b is"]
    for kw in reading_q_kw:
        if kw in last_human:
            signals.append("reading_question")
            break

    return signals


def detect_stt_garble(state: dict) -> bool:
    """Detect likely STT garble: short message with no recognizable content."""
    messages = state.get("messages", [])
    last_human = None
    for msg in reversed(messages[-3:]):
        if isinstance(msg, HumanMessage):
            last_human = msg.content.strip()
            break
    if not last_human:
        return False

    text = last_human.lower()
    words = text.split()

    # Only flag short messages (under 8 words)
    if len(words) > 8:
        return False

    # Check if it matches known patterns
    option_patterns = {"option a", "option b", "option c", "option d", "a", "b", "c", "d"}
    skip_patterns = {"skip", "next", "move on", "next question", "i don't know", "don't know", "no idea"}
    done_patterns = {"that's it", "i'm done", "done", "that's all", "i told you", "i already said",
                     "i already explained", "that's my answer"}
    meta_patterns = {"repeat", "say that again", "what", "huh", "sorry", "yes", "no", "okay",
                     "ready", "i'm ready", "go ahead"}
    all_known = option_patterns | skip_patterns | done_patterns | meta_patterns

    if text in all_known:
        return False
    for pattern in all_known:
        if pattern in text:
            return False

    # Check against current question's passage and key_points
    q = state.get("current_question") or {}
    passage_text = (q.get("passage_text", "") + " " + q.get("text", "")).lower()
    key_points = q.get("key_points", [])
    passage_and_kp = passage_text + " " + " ".join(kp.lower() for kp in key_points)

    # Extract substantive words (>3 chars)
    student_words = [w for w in words if len(w) > 3]
    if not student_words:
        return True  # Very short, no substantive words

    # If less than 30% of substantive words match passage content, likely garble
    matches = sum(1 for w in student_words if w in passage_and_kp)
    return matches < max(1, len(student_words) * 0.3)


def build_rule_context(state: dict) -> str:
    """Build tiered rule context for injection into system prompt.

    Tier 1 (always): EXAM_CONDUCT_SUMMARY (~150 tokens)
    Tier 2 (on just_advanced): Question presentation rules filtered by question type
    Tier 3 (on edge case signal): Matching edge_cases.md sections
    """
    # Tier 1: Exam conduct summary (always injected)
    if state.get("exam_type") == "clat_legal_reasoning":
        parts = [EXAM_CONDUCT_SUMMARY + "\n" + CLAT_EXAM_CONDUCT_ADDITION]
    else:
        parts = [EXAM_CONDUCT_SUMMARY]

    # Tier 2: Question presentation rules when advancing to a new question
    if state.get("just_advanced") and state.get("current_question"):
        q = state["current_question"]
        q_type = q.get("question_type", "long_answer")
        q_text = q.get("text", "").lower()
        qp_sections = _RULES_CACHE.get("question_presentation", {}).get("sections", {})

        # CLAT-specific rules injection
        if state.get("exam_type") == "clat_legal_reasoning":
            clat_sections = _RULES_CACHE.get("clat_legal_reasoning", {}).get("sections", {})
            passage_id = q.get("passage_id")
            prev_passage_id = state.get("current_passage_id")

            if passage_id and passage_id != prev_passage_id:
                # New passage transition
                if "passage presentation" in clat_sections:
                    parts.append(f"[PASSAGE PRESENTATION]\n{clat_sections['passage presentation']}")
                if "new-passage transitions" in clat_sections:
                    parts.append(f"[NEW PASSAGE]\n{clat_sections['new-passage transitions']}")
            else:
                # Same passage transition
                if "same-passage transitions" in clat_sections:
                    parts.append(f"[SAME PASSAGE]\n{clat_sections['same-passage transitions']}")

            if "legal mcq presentation" in clat_sections:
                parts.append(f"[LEGAL MCQ]\n{clat_sections['legal mcq presentation']}")

        # Map question_type to relevant section heading
        type_heading_map = {
            "multiple_choice": "multiple choice questions (mcqs)",
            "mcq": "multiple choice questions (mcqs)",
            "true_false": "true/false questions",
            "long_answer": "long answer / essay questions",
            "short_answer": "short answer questions",
            "fill_blank": "fill in the blank",
        }
        heading = type_heading_map.get(q_type)
        if heading and heading in qp_sections:
            parts.append(f"[QUESTION PRESENTATION — {q_type}]\n{qp_sections[heading]}")

        # After MCQ option selection rules
        if q_type in ("multiple_choice", "mcq") and "after mcq option selection" in qp_sections:
            parts.append(f"[AFTER MCQ SELECTION]\n{qp_sections['after mcq option selection']}")

        # Math/chemical/image sections if detected in question text
        if any(kw in q_text for kw in ["equation", "formula", "squared", "sqrt", "x^", "log", "sin", "cos"]):
            if "mathematical expressions" in qp_sections:
                parts.append(f"[MATH NOTATION]\n{qp_sections['mathematical expressions']}")
        if any(kw in q_text for kw in ["chemical", "h2o", "co2", "nacl", "compound", "element"]):
            if "chemical formulas" in qp_sections:
                parts.append(f"[CHEMICAL FORMULAS]\n{qp_sections['chemical formulas']}")
        if q.get("image_url") or q.get("image_description"):
            if "image-based questions" in qp_sections:
                parts.append(f"[IMAGE QUESTIONS]\n{qp_sections['image-based questions']}")

    # CLAT: Always inject legal probing guidelines with bloom-aware strategies
    if state.get("exam_type") == "clat_legal_reasoning":
        clat_sections = _RULES_CACHE.get("clat_legal_reasoning", {}).get("sections", {})
        if "legal probing guidelines" in clat_sections:
            probing_text = clat_sections["legal probing guidelines"]

            # Inject bloom-specific strategies
            q = state.get("current_question") or {}
            bloom = q.get("bloom_level", "remember")
            strategies = CLAT_PROBING_STRATEGIES.get(bloom, CLAT_PROBING_STRATEGIES["remember"])

            # Pick 1 random example per category so LLM sees different combos each turn
            initial = random.choice(strategies["initial_probes"])
            vague = random.choice(strategies["after_vague_answer"])
            good = strategies["after_good_answer"]
            good_example = random.choice(good) if isinstance(good, list) else good
            wrong_steer = random.choice(strategies.get("wrong_answer_steer", ["Not quite. What does the passage say?"]))

            strategy_note = (
                f"\n\n**THIS QUESTION's probing strategy ({bloom} level):**\n"
                f"Goal: {strategies['goal']}\n"
                f"- If right answer, probe deeper: \"{initial}\"\n"
                f"- If wrong answer, steer: \"{wrong_steer}\"\n"
                f"- If student is vague: \"{vague}\"\n"
                f"- If student gives specific answer: \"{good_example}\"\n"
                f"The examples above are ONE possible phrasing each. Do NOT copy verbatim.\n"
                f"Craft your probe using THIS question's specific legal facts from the passage.\n"
                f"Voice constraint: ~25 words max. Ground every probe in the passage."
            )
            parts.append(f"[LEGAL PROBING]\n{probing_text}{strategy_note}")

    # Tier 3: Edge case rules when signals detected
    edge_signals = detect_edge_case_signals(state)
    if edge_signals:
        ec_sections = _RULES_CACHE.get("edge_cases", {}).get("sections", {})
        signal_heading_map = {
            "hint": ["when student asks for help/hints", "student tries to get hints through questions",
                     "boundary testing"],
            "frustration": ["student says \"this is too hard\"", "student is upset/emotional",
                           "student confusion / frustration"],
            "skip": ["student wants to skip"],
            "answer_change": ["student changes their answer"],
            "going_back": ["student asks to go back"],
            "repeat": ["repeating questions"],
            "technical": ["when you can't understand", "student reports connection problems",
                         "student can't hear you"],
            "reading_question": ["student reads question aloud"],
        }
        for signal in edge_signals:
            headings = signal_heading_map.get(signal, [])
            matched = []
            for h in headings:
                if h in ec_sections:
                    matched.append(ec_sections[h])
            if matched:
                parts.append(f"[EDGE CASE RULES — {signal}]\n" + "\n\n".join(matched))
            else:
                # Fallback: include all edge case content for this signal
                # Search for partial heading matches
                for sec_heading, sec_content in ec_sections.items():
                    if signal.replace("_", " ") in sec_heading:
                        parts.append(f"[EDGE CASE RULES — {sec_heading}]\n{sec_content}")

    return "\n\n".join(parts)


GREETING_PROMPT = """You just connected to a new exam/study session.

**YOUR FIRST TURN:**
- Welcome the student warmly but professionally
- State: This exam has {total_questions} questions, {duration_minutes} minutes
- Brief rules: "I'll read each question clearly. Say 'next' when ready to continue."
- Ask: "Ready to begin when you are!"

**DO NOT present the first question yet.** Wait for student confirmation."""


# ============================================================
# CONTEXT MANAGEMENT - Running Summary Prompts
# ============================================================

EXAM_SUMMARY_PROMPT = """You are summarizing an exam session for context continuity. Focus on:
1. Questions asked (by number) and whether the student answered
2. Answer quality indicators (correct/partial/incorrect if apparent from responses)
3. Any clarifications the student requested (repeated questions, asked for clarity)
4. Current position in the exam

IMPORTANT: Do NOT include passage content, legal principles, or case names in the summary.
Only track question numbers, student performance, and session flow. The current question's
passage is provided separately — mixing passage content from different questions causes confusion.

Keep it factual and structured. This is an assessment context.

EXISTING SUMMARY:
{existing_summary}

NEW CONVERSATION TO ADD:
{conversation}

UPDATED SUMMARY (extend the existing summary with new information):"""



# ============================================================
# CONTEXT MANAGEMENT - Summarization Functions
# ============================================================

def should_update_summary(state: State) -> bool:
    """
    Check if we need to update the running summary based on thresholds.
    Does NOT delete messages - just indicates if summary update needed.
    Only counts actual conversation messages (Human + AI with content), not tool messages.
    """
    messages = state.get("messages", [])
    summary_index = state.get("summary_message_index", 0)

    # Filter to only conversation messages (Human + AI with actual content)
    # Excludes: SystemMessage, ToolMessage, AIMessage with empty content (tool calls)
    unsummarized_msgs = [
        m for m in messages[summary_index:]
        if isinstance(m, (HumanMessage, AIMessage)) and m.content
    ]

    # CLAT: passage transitions handle summarization — no mid-passage triggers
    if state.get("exam_type") == "clat_legal_reasoning":
        return False
    else:
        threshold = SUMMARIZATION_TRIGGER_THRESHOLD
        char_threshold = SUMMARIZATION_CHAR_THRESHOLD

    unsummarized_count = len(unsummarized_msgs)
    if unsummarized_count < threshold:
        return False

    # Check char count of conversation messages only
    unsummarized_chars = sum(len(m.content) for m in unsummarized_msgs)

    if unsummarized_chars >= char_threshold:
        print(f"📊 Summarization triggered: {unsummarized_chars} chars >= {char_threshold}")
        return True

    if unsummarized_count >= threshold:
        print(f"📊 Summarization triggered: {unsummarized_count} conversation messages >= {threshold}")
        return True

    return False


_SUMMARY_LLM = None


def _summary_llm() -> ChatOpenAI:
    global _SUMMARY_LLM
    if _SUMMARY_LLM is None:
        kwargs = ({"model_kwargs": {"reasoning_effort": "none"}} if EXAM_SUMMARY_MODEL.startswith("gpt-6")
                  else {"temperature": 0})
        _SUMMARY_LLM = ChatOpenAI(model=EXAM_SUMMARY_MODEL, api_key=OPENAI_API_KEY, max_tokens=1024, **kwargs)
    return _SUMMARY_LLM


def summarization_node(state: State) -> dict:
    """
    Update running summary with newly unsummarized messages.
    NEVER deletes messages - they stay for CorrectionReport at end.
    """
    messages = state.get("messages", [])
    existing_summary = state.get("running_summary", "")
    summary_index = state.get("summary_message_index", 0)

    # For CLAT: summarize ALL old-passage messages on passage transition.
    # The last N messages are from the old passage and not useful for the new one.
    is_clat = state.get("exam_type") == "clat_legal_reasoning"
    if is_clat:
        end_index = len(messages)
    else:
        end_index = max(0, len(messages) - CONTEXT_MESSAGES_TO_LLM)
    messages_to_summarize = messages[summary_index:end_index]

    if not messages_to_summarize:
        print("⏭️ No messages to summarize")
        return {}

    # Format conversation for summarization
    convo_lines = []
    for m in messages_to_summarize:
        if isinstance(m, HumanMessage):
            convo_lines.append(f"Student: {m.content}")
        elif isinstance(m, AIMessage) and m.content:
            # Truncate long responses to avoid context overflow
            convo_lines.append(f"Agent: {m.content[:300]}")

    convo_text = "\n".join(convo_lines)

    summary_llm = _summary_llm()

    prompt = EXAM_SUMMARY_PROMPT.format(
        existing_summary=existing_summary or "None yet - this is the first summary.",
        conversation=convo_text[-3000:]  # Limit input to avoid context overflow
    )

    try:
        response = summary_llm.invoke([SystemMessage(content=prompt)])
        new_summary = response.content.strip()
        if not new_summary:
            print("⚠️ Empty summary returned, keeping existing state")
            return {}
        print(f"✂️ Summarized {len(messages_to_summarize)} messages into {len(new_summary)} chars")
    except Exception as e:
        print(f"⚠️ Summarization failed: {e}")
        return {}

    return {
        "running_summary": new_summary,
        "summary_message_index": end_index,
    }


def check_time_warnings(state: State) -> tuple[Optional[str], dict]:
    """
    Check if we need to warn about remaining time.

    Args:
        state: Current exam state

    Returns:
        Tuple of (warning_message, state_updates)
        warning_message is None if no warning needed
    """
    if not state.get("exam_start_time"):
        return None, {}

    elapsed = time.time() - state["exam_start_time"]
    duration_secs = (state.get("duration_minutes") or 40) * 60
    remaining = duration_secs - elapsed

    state_updates = {}

    # Warn at 5 min, 2 min, 1 min
    if remaining <= 60 and not state.get("warned_1min"):
        state_updates["warned_1min"] = True
        return "One minute remaining in your exam.", state_updates
    elif remaining <= 120 and not state.get("warned_2min"):
        state_updates["warned_2min"] = True
        return "Two minutes remaining.", state_updates
    elif remaining <= 300 and not state.get("warned_5min"):
        state_updates["warned_5min"] = True
        return "Five minutes remaining.", state_updates

    return None, state_updates


def _check_key_point_coverage(messages: list, key_points: list[str], options: list[str] | None = None) -> tuple[bool, int, int, bool]:
    """Check if recent student messages cover the key points.

    Returns (is_covered, covered_count, total_count, has_option_recital)

    If options are provided, filters out student messages that are just
    reciting an option verbatim (not genuine reasoning).
    """
    if not key_points:
        return False, 0, 0, False

    # Collect recent human messages (last 6 messages to catch current question's exchanges)
    human_messages = [
        m.content.lower() for m in messages[-6:]
        if isinstance(m, HumanMessage) and m.content
    ]

    # Filter out messages that are just reciting an option text
    has_option_recital = False
    if options and human_messages:
        opt_words_sets = [set(opt.lower().split()) for opt in options]
        filtered = []
        for msg in human_messages:
            msg_words = set(msg.split())
            is_option_recital = any(
                len(msg_words & opt_set) / max(len(opt_set), 1) > 0.7
                for opt_set in opt_words_sets
            )
            if is_option_recital:
                has_option_recital = True
            else:
                filtered.append(msg)
        human_messages = filtered

    student_text = " ".join(human_messages)

    if not student_text:
        return False, 0, len(key_points), has_option_recital

    # Legal stop words that appear in nearly any legal answer — filter to avoid false positives
    legal_stop_words = frozenset({"argument", "strongest", "principle", "based", "case", "court",
                                   "legal", "question", "answer", "option", "reason", "passage",
                                   "correct", "because", "think", "would", "should"})

    covered = 0
    for kp in key_points:
        # Extract meaningful words (>3 chars, excluding legal stop words) from key point
        kp_words = [w for w in kp.lower().split() if len(w) > 3 and w not in legal_stop_words]
        if not kp_words:
            covered += 1  # Trivial key point
            continue
        # Check if at least 60% of substantive words appear in student text
        matches = sum(1 for w in kp_words if w in student_text)
        if matches >= max(1, len(kp_words) * 0.6):
            covered += 1

    total = len(key_points)
    is_covered = covered >= max(1, total * 0.8)  # 80% threshold
    return is_covered, covered, total, has_option_recital


def build_question_context(state: State) -> str:
    """Build the question context string for prompt injection."""
    current_index_display = state["current_index"] + 1

    # Session just started - greet first
    if not state.get("exam_started"):
        if state.get("exam_type") == "clat_legal_reasoning":
            return CLAT_GREETING_PROMPT.format(
                total_questions=state.get("total_questions", "?"),
                duration_minutes=state.get("duration_minutes") or 40
            )
        return GREETING_PROMPT.format(
            total_questions=state.get("total_questions", "?"),
            duration_minutes=state.get("duration_minutes") or 40
        )

    # Question loaded - inject into prompt
    if state.get("current_question"):
        q = state["current_question"]

        # Build image context if present
        image_context = ""
        if q.get("image_description"):
            image_context = f"\n[IMAGE CONTEXT - What the image shows]\n{q.get('image_description')}\n"

        # Build key points list for Socratic probing
        key_points = q.get("key_points", [])
        key_points_str = "\n".join(f"  - {kp}" for kp in key_points) if key_points else "  (none)"

        # Determine probing guidance based on question type and bloom level
        bloom = q.get('bloom_level', 'remember')
        q_type = q.get('question_type', 'long_answer')

        if state.get("exam_type") == "clat_legal_reasoning":
            max_probes = CLAT_MAX_PROBES.get(bloom, 2)
        elif q_type == 'short_answer':
            max_probes = 1
        else:
            max_probes = GENERAL_MAX_PROBES.get(bloom, 2)

        bloom_probe_goals = {
            "remember": "Test recall: can they state the rule/test/conditions?",
            "understand": "Test comprehension: can they explain the principle in own words?",
            "apply": "Test application: can they connect principle to specific facts?",
            "analyze": "Test analysis: can they compare, decompose, find counterevidence?",
            "evaluate": "Test judgment: can they engage counterarguments and defend their choice?",
        }

        if q_type == 'multiple_choice':
            goal = bloom_probe_goals.get(bloom, "Probe for reasoning.")
            probe_hint = f"MCQ ({bloom}): {goal} Max {max_probes} follow-ups."
        elif q_type == 'true_false':
            probe_hint = f"True/False: After student answers, ask WHY. Max {max_probes} follow-ups."
        elif q_type == 'short_answer':
            probe_hint = f"Short answer: Accept brief answers. Max {max_probes} follow-up if incomplete."
        else:
            probe_hint = f"Probe for missing key_points. Max {max_probes} follow-ups."

        # When just_advanced, LLM must announce transition and read the new question
        advance_directive = ""
        if state.get("just_advanced"):
            advance_directive = f"""
**>>> YOU JUST ADVANCED TO QUESTION {current_index_display}. <<<**
First, briefly announce the transition (e.g., "Moving to question {current_index_display}.").
Then read the full question text aloud to the student.
"""

        # Build passage section for CLAT passage-based questions
        passage_section = ""
        passage_id = q.get("passage_id")
        passage_text = q.get("passage_text", "")

        if passage_id and passage_text:
            prev_passage_id = state.get("current_passage_id")
            if passage_id != prev_passage_id:
                # New passage — include full text + read directive
                passage_section = f"""
[PASSAGE — READ THIS ALOUD BEFORE THE QUESTION]
Chapter: {q.get('passage_chapter', 'N/A')}
Section: {q.get('passage_section', 'N/A')}

{passage_text}

**READ the passage above aloud to the student, then present the question.**
"""
                # Inject passage review with performance assessment
                perf = state.get("passage_performance")
                if perf:
                    total = perf["total_questions"]
                    if perf["rushed"] > total / 2:
                        tone = "Student RUSHED through. Encourage slowing down."
                    elif perf["struggled"] > total / 2:
                        tone = "Student struggled. Be supportive."
                    elif perf["skipped"] + perf["partial"] > total / 3:
                        tone = "Student skipped some. Push for engagement."
                    elif perf["answered"] == total and perf["rushed"] == 0:
                        tone = "Student did well. Push for deeper analysis."
                    else:
                        tone = "Mixed performance. Transition naturally."

                    passage_review = f"""
[PASSAGE REVIEW — Comment briefly before reading the new passage]
Previous passage ({perf['passage_chapter']} — {perf['passage_section']}):
{perf['answered']}/{total} answered, {perf['skipped']} skipped | {perf['rushed']} rushed, {perf['struggled']} struggled
Tone: {tone}

Make a BRIEF natural comment (1-2 sentences). Examples:
- "Good command of that area. This next passage covers different ground."
- "You moved through that quickly. Take your time on this one — I want to hear your reasoning."
- "That was a tough passage. Fresh start here."
Do NOT list statistics. Speak naturally, then read the new passage.
"""
                    passage_section = passage_review + passage_section

                if state.get("just_advanced"):
                    advance_directive = """
**>>> YOU JUST ADVANCED TO A NEW PASSAGE. READ THE PASSAGE ALOUD FIRST, THEN THE QUESTION. <<<**
Do NOT skip the passage. Read it completely, then present the question and options.
"""
            else:
                # Same passage — don't re-read
                passage_section = f"""
[SAME PASSAGE AS BEFORE — DO NOT re-read it. Just present the question.]
Passage: {q.get('passage_chapter', 'N/A')} > {q.get('passage_section', 'N/A')} (already read aloud)
"""

        # Build context line — full passage context for CLAT, truncated for general
        if passage_id:
            context_line = f"Passage context: {q.get('passage_chapter', 'N/A')} — {q.get('passage_section', 'N/A')}"
            if q.get("tested_concepts"):
                context_line += f" — Tested concepts: {', '.join(q['tested_concepts'])}"
        else:
            context_line = f"Syllabus context: {q.get('context', 'N/A')[:500]}..."

        # Last-question marker — belt-and-suspenders with system prompt instruction
        total_questions = state.get("total_questions", 0)
        last_q_marker = ""
        if current_index_display == total_questions:
            last_q_marker = "\n[LAST QUESTION — do NOT offer to \"move to next question\". Offer to finalize or end the exam.]\n"

        # Exam mode: context is internal reference only
        return f"""{advance_directive}
{passage_section}
[CURRENT QUESTION - DO NOT call advance_to_next_question unless moving to next]
Question {current_index_display}: {q['text']}
Type: {q_type}
Options: {', '.join(q.get('options', [])) or 'N/A (long answer)'}
{image_context}
[INTERNAL REFERENCE - DO NOT reveal to student]
Correct answer: {q.get('correct_answer', 'N/A')}
Key points (probe for these — ask about them, NEVER state them):
{key_points_str}
Probing: {probe_hint}
{context_line}
{last_q_marker}

[KEY POINT COVERAGE CHECK]
Before responding, check: has the student's EXPLANATION (not just their option choice) already addressed ALL key points above?
If YES → call advance_to_next_question(reason="answered") immediately. Do not probe further.
If NO → probe for the SPECIFIC missing key point(s) only.
If student asked to MOVE ON → call advance_to_next_question(reason="partial") immediately. Do not probe."""

    # No question loaded — exam is complete
    if state.get("just_advanced"):
        return "[ALL QUESTIONS COMPLETE. Tell the student the exam is finished and thank them.]"

    return "[ERROR: No question loaded. This shouldn't happen.]"


def agent(state: State) -> State:
    """Reasoning step: LLM decides to answer or call a tool."""

    # After greeting turn, flip exam_started BEFORE building question context
    # so the LLM receives the actual question, not the greeting prompt again.
    # Also set just_advanced so the LLM reads Q1 aloud instead of treating
    # the student's "yes"/"next" confirmation as an answer to Q1.
    if not state.get("exam_started") and len(state["messages"]) > 2:
        state["exam_started"] = True
        state["just_advanced"] = True

    # Snapshot: just_advanced is cleared later (after Q presentation) but the
    # follow-up count increment at the bottom must use the ORIGINAL value —
    # otherwise Q presentations inflate the count.
    was_just_advanced = state.get("just_advanced", False)

    current_index_display = state["current_index"] + 1

    # Build the question context
    question_context = build_question_context(state)

    # Inject running summary for context continuity
    running_summary = state.get("running_summary", "")
    if running_summary:
        summary_section = f"""
[SESSION CONTEXT - Internal reference, do not read aloud]
{running_summary}
---
"""
    else:
        summary_section = ""

    # Build exam mode system prompt — select CLAT or general variant.
    # Templates are now pure static strings (no .format() interpolation), so the
    # leading ~2k tokens form a stable cacheable prefix across all turns and
    # sessions. Per-session/per-turn dynamic state is appended at the END.
    base_prompt = CLAT_EXAM_MODE_PROMPT if state.get("exam_type") == "clat_legal_reasoning" else EXAM_MODE_PROMPT

    # Inject student persona (mastery context) if available
    persona_section = ""
    persona = state.get("student_persona")
    if persona:
        weak = ", ".join(c["name"] for c in persona.get("weak_concepts", [])[:5])
        strong = ", ".join(c["name"] for c in persona.get("strong_concepts", [])[:3])
        gaps = ", ".join(
            f"{g['concept']} (needed for {g['needed_for']})"
            for g in persona.get("prerequisite_gaps", [])
        )
        persona_section = f"""
[STUDENT PROFILE — adapt your behavior, do NOT read this aloud]
Weak areas: {weak or 'none identified'}
Strong areas: {strong or 'none identified'}
Overall mastery: {persona.get('overall_mastery', 'unknown')}
Prerequisite gaps: {gaps or 'none'}
When the student answers questions related to their weak areas, ask one brief follow-up
to check depth of understanding before moving on. For strong areas, accept answers quickly.
If you notice improvement on previously weak concepts, briefly acknowledge it.
"""

    # Build tiered rule context (conduct summary + question presentation + edge cases)
    rule_context = build_rule_context(state)

    # Per-session exam state — small dynamic block appended near the end so it
    # doesn't break the cache prefix for the static templates above.
    exam_state_section = f"""
[EXAM STATE]
Exam: {state["qp_id"]}, Question {current_index_display} of {state.get("total_questions", "?")}.
Duration: {state.get("duration_minutes") or 40} minutes.
Exam start time: {state.get("exam_start_time") or time.time()}
"""

    # Combine: STATIC base FIRST (cacheable), then everything dynamic.
    # Order within the dynamic suffix is roughly stability-descending:
    # persona (per-session, stable) -> rules (per-question) -> exam_state (per-turn)
    # -> summary (per-turn, most volatile) -> question_context (per-question).
    full_prompt = (
        base_prompt
        + persona_section
        + "\n\n" + rule_context
        + "\n\n" + exam_state_section
        + "\n\n" + summary_section
        + question_context
    )

    # === Key Point Coverage + Follow-up Cap Check ===
    advance_signal = ""
    q = state.get("current_question") or {}
    key_points = q.get("key_points", [])
    bloom = q.get("bloom_level", "remember")
    is_clat = state.get("exam_type") == "clat_legal_reasoning"
    max_probes = CLAT_MAX_PROBES.get(bloom, 2) if is_clat else GENERAL_MAX_PROBES.get(bloom, 3)
    follow_ups = state.get("follow_up_count", 0)
    is_last_question = (state.get("current_index", 0) + 1) == state.get("total_questions", 0)

    if state.get("waiting_for_passage_ack"):
        pass  # Skip advance signal — student hasn't answered yet, just acknowledged passage
    elif not state.get("just_advanced") and state.get("exam_started"):
        # Priority 1: STT garble detection — ask to repeat, don't count as probe
        if is_clat and detect_stt_garble(state):
            advance_signal = "\n\n[SYSTEM: The student's last response appears to be garbled audio (STT misrecognition). Do NOT treat it as a real answer. Say: \"I didn't catch that clearly. Could you say that again?\" Do NOT call advance_to_next_question.]\n"
            state["_stt_garble_detected"] = True
            print("🔇 STT garble detected — asking to repeat")

        # Priority 2: Student signals they're done ("that's it", "I'm done", etc.)
        elif follow_ups >= 1 and "done_signal" in detect_edge_case_signals(state):
            if is_last_question:
                advance_signal = "\n\n[SYSTEM: Student has indicated they're done explaining. ADVANCE NOW. Wrap up warmly and call advance_to_next_question(reason=\"answered\"). Do NOT probe further.]\n"
            else:
                advance_signal = "\n\n[SYSTEM: Student has indicated they're done explaining. ADVANCE NOW. Acknowledge briefly and call advance_to_next_question(reason=\"answered\"). Do NOT probe further.]\n"
            print(f"✅ Done signal detected after {follow_ups} probes, advancing")

        else:
            is_covered, covered, total, has_option_recital = _check_key_point_coverage(state["messages"], key_points, q.get("options"))
            min_probes_before_advance = 1 if is_clat else 2
            remaining_probes = max(0, min_probes_before_advance - follow_ups)

            if has_option_recital and not is_covered:
                # Student just read back the option text — not genuine reasoning
                advance_signal = "\n\n[SYSTEM: The student just recited the option text verbatim instead of explaining their reasoning. This does NOT count as understanding. Do NOT advance. Ask them to explain WHY they chose that option in their own words. Do NOT call advance_to_next_question.]\n"
                print(f"🔁 Option recital detected — forcing probe")
            elif is_covered and remaining_probes == 0:
                advance_signal = f"\n\n[SYSTEM: Student's answer covers {covered}/{total} key points after {follow_ups} probes. ADVANCE NOW. Call advance_to_next_question(reason=\"answered\"). Do NOT ask another follow-up.]\n"
                print(f"✅ Key points covered ({covered}/{total}) after {follow_ups} probes, signaling advance")
            elif is_covered and remaining_probes > 0:
                advance_signal = f"\n\n[SYSTEM: Student covers {covered}/{total} key points but only probed {follow_ups} time(s). Ask {remaining_probes} more bloom-level follow-up(s) testing deeper understanding. Do NOT call advance yet.]\n"
                print(f"📊 Key points covered ({covered}/{total}) but only {follow_ups} probes — requesting {remaining_probes} more")

            if follow_ups >= max_probes and not is_covered:
                edge_signals = detect_edge_case_signals(state)
                if "skip" in edge_signals:
                    if is_last_question:
                        advance_signal = "\n\n[SYSTEM: Student wants to move on — LAST QUESTION. Wrap up warmly and call advance_to_next_question(reason=\"partial\"). Do NOT probe further.]\n"
                    else:
                        advance_signal = "\n\n[SYSTEM: Student wants to move on. Acknowledge and call advance_to_next_question(reason=\"partial\"). Do NOT probe further.]\n"
                else:
                    if is_last_question:
                        advance_signal = f"\n\n[SYSTEM: FOLLOW-UP CAP REACHED ({follow_ups}/{max_probes}) — LAST QUESTION. Wrap up warmly and call advance_to_next_question(reason=\"partial\"). Do NOT probe further.]\n"
                    else:
                        advance_signal = f"\n\n[SYSTEM: FOLLOW-UP CAP REACHED ({follow_ups}/{max_probes}). Student is stuck. Wrap up warmly and call advance_to_next_question(reason=\"partial\"). Do NOT probe further.]\n"
                print(f"⚡ Follow-up cap reached ({follow_ups}/{max_probes}), signaling graceful advance")

    if advance_signal:
        full_prompt += advance_signal

    # Inject explicit state at the END of the prompt (recency position = highest attention).
    # Tells the LLM exactly what action to take — positive framing, not prohibition.
    if not state.get("just_advanced") and state.get("exam_started"):
        if follow_ups < 1:
            full_prompt += f"\n\n[YOUR NEXT ACTION: Ask a follow-up probe question. You have probed 0 times. advance_to_next_question is locked until you probe.]\n"
        elif follow_ups >= 1 and not advance_signal:
            full_prompt += f"\n\n[STATE: probes_done={follow_ups}/{max_probes}. advance_to_next_question is available.]\n"

    system_message = SystemMessage(content=full_prompt)

    # Message windowing - only pass last N conversation messages to LLM.
    # Advance tool calls are stripped via RemoveMessage in advance_question node,
    # so messages are clean. Include tool call groups for get_time_remaining etc.
    all_msgs = state["messages"]
    is_clat = state.get("exam_type") == "clat_legal_reasoning"

    if is_clat:
        # CLAT: include ALL messages since last summarization (= current passage)
        passage_start = state.get("summary_message_index", 0)
        recent_messages = [m for m in all_msgs[passage_start:] if not isinstance(m, SystemMessage)]
    else:
        recent_messages = []
        conv_count = 0  # Count of conversation turns (Human + AI with content)
        i = len(all_msgs) - 1
        while i >= 0 and conv_count < CONTEXT_MESSAGES_TO_LLM:
            m = all_msgs[i]
            if isinstance(m, ToolMessage):
                # Collect entire tool call group: ToolMessage(s) + their preceding AIMessage
                tool_group = [m]
                i -= 1
                while i >= 0 and isinstance(all_msgs[i], ToolMessage):
                    tool_group.insert(0, all_msgs[i])
                    i -= 1
                # The AIMessage with tool_calls that triggered these
                if i >= 0 and isinstance(all_msgs[i], AIMessage):
                    tool_group.insert(0, all_msgs[i])
                    i -= 1
                recent_messages = tool_group + recent_messages
            elif isinstance(m, AIMessage):
                if m.content:
                    recent_messages.insert(0, m)
                    conv_count += 1
                    i -= 1
                else:
                    i -= 1
            elif isinstance(m, HumanMessage):
                recent_messages.insert(0, m)
                conv_count += 1
                i -= 1
            else:
                i -= 1  # Skip SystemMessages from state

    if not recent_messages:
        recent_messages = [HumanMessage(content="[Session connected]")]
    messages = [system_message] + recent_messages

    if state.get("waiting_for_passage_ack") and not state.get("just_advanced"):
        # Student acknowledged passage (said "ready") — now present the question
        # Guard: only when NOT just_advanced (just_advanced means we just came from
        # the advance node in the same invocation, not from the student saying "ready")
        q = state.get("current_question")
        if q:
            idx = state.get("current_index", 0) + 1
            text = f"Question {idx}: {q['text']}"
            if q.get("options"):
                text += " Take a look at the options on your screen."
            response = AIMessage(content=text)
        else:
            response = AIMessage(content="Let's continue.")
        state["waiting_for_passage_ack"] = False
        state["messages"].append(response)
        return state  # Skip LLM call entirely

    if state.get("just_advanced"):
        # Post-advance: present the new question using a template.
        # We skip the LLM call entirely because Groq's gpt-oss-120b hallucinates
        # tool calls even with tool_choice="none", causing 400 errors ~70% of the time.
        # See: https://community.groq.com/t/gpt-oss-20b-calling-tools-unasked/650
        q = state.get("current_question")
        pre_advance = state.get("pre_advance_content") or ""

        if q:
            idx = state.get("current_index", 0) + 1
            # Check if this is a passage transition (flag set by advance_question)
            if state.get("is_passage_transition"):
                # Passage transition — output only the transition comment.
                # Passage reading + "ready?" handled by realtime_exam.py.
                if pre_advance:
                    response = AIMessage(content=pre_advance)
                else:
                    response = AIMessage(content="Let's move to the next section.")
                state["is_passage_transition"] = False
                # Keep waiting_for_passage_ack = True — cleared on next student turn
            else:
                text = f"Question {idx}: {q['text']}"
                if q.get("options"):
                    text += " Take a look at the options on your screen."
                # Prepend the graceful transition message if available
                if pre_advance:
                    text = f"{pre_advance} {text}"
                response = AIMessage(content=text)
        else:
            if pre_advance:
                response = AIMessage(content=pre_advance)
            else:
                response = AIMessage(content="That wraps up the exam. Thank you for your participation.")
        state["just_advanced"] = False
        state["pre_advance_content"] = None
    else:
        # Multi-provider: try providers in order (set by select_exam_llm at session start)
        response = invoke_with_fallback(messages, _provider_order)

        # Cache-hit telemetry (OpenAI returns cached_tokens in usage details)
        try:
            usage = getattr(response, "usage_metadata", None) or {}
            details = usage.get("input_token_details") or {}
            cached = details.get("cache_read") or 0
            in_total = usage.get("input_tokens") or 0
            if in_total:
                pct = (100 * cached // in_total) if cached else 0
                print(f"Exam LLM tokens: in={in_total} cached={cached} ({pct}%) out={usage.get('output_tokens', 0)}")
        except Exception:
            pass

    # Follow-up cap safety net: ensure graceful exit when cap is reached
    if (follow_ups >= max_probes and not was_just_advanced
            and state.get("exam_started")):
        # Pick a varied graceful message (avoid repetition)
        _graceful_options = (
            ["That wraps up the exam.", "And that's the last question. Well done."]
            if is_last_question else
            ["Let's move on.", "Next question.", "Let's try the next one.", "Moving on."]
        )
        graceful_msg = random.choice(_graceful_options)

        if not (hasattr(response, 'tool_calls') and response.tool_calls):
            # Case 1: LLM ignored cap entirely — force the advance
            print(f"⚡ Force-advancing: LLM ignored cap ({follow_ups}/{max_probes})")
            response = AIMessage(
                content=graceful_msg,
                tool_calls=[{
                    "id": f"force_{uuid.uuid4().hex[:8]}",
                    "name": "advance_to_next_question",
                    "args": {"reason": "partial"}
                }]
            )
        elif not response.content:
            # Case 2: LLM called advance but without a graceful message — inject one
            print(f"⚡ Cap reached: injecting graceful exit message")
            response = AIMessage(
                content=graceful_msg,
                tool_calls=response.tool_calls,
            )

    state["messages"].append(response)

    # Increment follow_up_count for probing responses (not question presentations, not tool calls)
    # Use was_just_advanced (snapshot from start of turn) — state["just_advanced"] is already
    # cleared by this point, which would incorrectly count Q presentations as follow-ups.
    # Skip increment for STT garble (don't penalize student for bad audio).
    if state.pop("_stt_garble_detected", False):
        pass  # Don't count garbled input as a probe turn
    elif (not was_just_advanced and state.get("exam_started")):
        if not (hasattr(response, 'tool_calls') and response.tool_calls):
            state["follow_up_count"] = state.get("follow_up_count", 0) + 1

    # NOTE: response_type / response_options are no longer set here.
    # Data channel messages are now sent by realtime_exam.py using
    # index-change detection via aget_state(), not keyword matching.

    # Update current_passage_id AFTER build_question_context/build_rule_context
    # used the stale value for new-passage detection
    q = state.get("current_question")
    if q and q.get("passage_id"):
        state["current_passage_id"] = q["passage_id"]

    return state


# SafeToolNode: catches tool exceptions and returns error ToolMessage
# instead of crashing the entire graph invocation (which causes student silence)
class SafeToolNode(ToolNode):
    async def ainvoke(self, state, config=None):
        try:
            return await super().ainvoke(state, config)
        except Exception as e:
            print(f"❌ Tool error: {e}")
            last_msg = state["messages"][-1]
            tool_call_id = last_msg.tool_calls[0]["id"] if hasattr(last_msg, "tool_calls") and last_msg.tool_calls else "error"
            return {"messages": [ToolMessage(
                content=f"[ERROR] Tool failed: {str(e)}. Please try again or skip.",
                tool_call_id=tool_call_id
            )]}

    def invoke(self, state, config=None):
        try:
            return super().invoke(state, config)
        except Exception as e:
            print(f"❌ Tool error: {e}")
            last_msg = state["messages"][-1]
            tool_call_id = last_msg.tool_calls[0]["id"] if hasattr(last_msg, "tool_calls") and last_msg.tool_calls else "error"
            return {"messages": [ToolMessage(
                content=f"[ERROR] Tool failed: {str(e)}. Please try again or skip.",
                tool_call_id=tool_call_id
            )]}

tool_node = SafeToolNode(tools)


def advance_question(state: State) -> Command:
    """Handle advance_to_next_question: update state, remove tool noise, route to agent."""
    messages = state["messages"]
    last_msg = messages[-1]  # AIMessage with tool_calls

    # Extract reason from tool call args
    reason = "answered"
    for tc in getattr(last_msg, 'tool_calls', []):
        if tc["name"] == "advance_to_next_question":
            reason = tc["args"].get("reason", "answered")
            break

    # Hard guard: block advance if student hasn't been probed at least once
    follow_ups = state.get("follow_up_count", 0)
    if follow_ups < 1 and reason == "answered":
        print(f"🚫 Advance blocked: follow_up_count={follow_ups}, must probe at least once")
        tool_call_id = None
        for tc in getattr(last_msg, 'tool_calls', []):
            if tc["name"] == "advance_to_next_question":
                tool_call_id = tc["id"]
                break
        # Check if student gave reasoning or just a bare option
        last_human = None
        for m in reversed(messages):
            if isinstance(m, HumanMessage) and m.content:
                last_human = m.content.strip()
                break
        is_bare_option = last_human and len(last_human) <= 30
        if is_bare_option:
            error_content = "ERROR: Cannot advance yet. The student only gave a bare option without explanation. Ask them WHY they chose that option. Do NOT call advance_to_next_question until you have probed at least once."
        else:
            error_content = "ERROR: Cannot advance yet. The student gave initial reasoning but you must probe deeper before advancing. Ask a follow-up that tests their understanding — e.g., which part of the passage supports that, how they would counter an opposing argument, or what specific legal element is satisfied. Do NOT call advance_to_next_question until you have probed at least once."
        error_msg = ToolMessage(
            content=error_content,
            tool_call_id=tool_call_id or "unknown",
        )
        return Command(update={"messages": [error_msg]}, goto="agent")

    # Save graceful transition text before removing the AIMessage
    pre_advance_content = last_msg.content if last_msg.content else None

    # Track time for previous question
    prev_index = state.get("current_index", 0)
    updates = {
        "messages": [RemoveMessage(id=last_msg.id)],  # Strip tool-calling AIMessage
        "just_advanced": True,
        "follow_up_count": 0,  # Reset probing counter for next question
        "pre_advance_content": pre_advance_content,
    }

    # Time tracking
    time_per_q = dict(state.get("time_per_question") or {})
    question_start = state.get("question_start_time")
    current_q = state.get("current_question") or {}
    if question_start:
        actual_time = time.time() - question_start
        expected_time = current_q.get("expected_time", 90)  # already in seconds
        ratio = actual_time / expected_time if expected_time > 0 else 1
        status = "rushed" if ratio < 0.3 else "struggled" if ratio > 2.0 else "normal"
        time_per_q[prev_index] = {
            "actual_secs": round(actual_time, 1),
            "expected_secs": expected_time,
            "status": status,
            "completion_status": reason,
            "difficulty": current_q.get("difficulty"),
            "bloom_level": current_q.get("bloom_level"),
            "passage_id": current_q.get("passage_id"),
        }
        updates["time_per_question"] = time_per_q
        print(f"⏱️ Q{prev_index + 1} time: {actual_time:.1f}s (expected {expected_time}s) - {status}, {reason}")

    # Fetch next question from Redis
    next_index = prev_index + 1
    qp_key = f"qp:{state['qp_id']}:questions"
    try:
        questions = r.json().get(qp_key)
    except Exception as e:
        print(f"❌ Redis error fetching questions: {e}")
        questions = None

    # Compute passage counts for frontend header (e.g. "Passage 1 of 3")
    unique_passages = []
    if questions and isinstance(questions, list):
        seen = set()
        for _q in questions:
            pid = _q.get("passage_id")
            if pid and pid not in seen:
                seen.add(pid)
                unique_passages.append(pid)

    is_passage_transition = False
    if not questions or not isinstance(questions, list) or next_index >= len(questions):
        updates["current_question"] = None
        print(f"🎯 Exam complete signal received")
    else:
        q = questions[next_index]
        updates["current_index"] = next_index
        updates["current_question"] = {
            "text": q.get('text', ''),
            "question_type": q.get('question_type', 'long_answer'),
            "options": q.get('options', []),
            "context": q.get('context', ''),
            "expected_time": q.get('expected_time', 5),
            "difficulty": q.get('difficulty', 'basic'),
            "bloom_level": q.get('bloom_level', 'remember'),
            "correct_answer": q.get('correct_answer', ''),
            "key_points": q.get('key_points', []),
            "image_url": q.get('image_url'),
            "image_description": q.get('image_description'),
            # CLAT passage fields
            "passage_id": q.get('passage_id'),
            "passage_text": q.get('passage_text', ''),
            "passage_chapter": q.get('passage_chapter', ''),
            "passage_section": q.get('passage_section', ''),
            "passage_highlight": q.get('passage_highlight'),
            "tested_concepts": q.get('tested_concepts', []),
        }
        # Add passage position info for frontend header
        pid = q.get("passage_id")
        if pid and pid in unique_passages:
            updates["current_question"]["_passage_number"] = unique_passages.index(pid) + 1
            updates["current_question"]["_total_passages"] = len(unique_passages)
        updates["question_start_time"] = time.time()
        print(f"📝 Advanced to question {next_index + 1}")

        # Detect passage transition and aggregate stats for CLAT
        next_passage_id = q.get("passage_id")
        current_pid = state.get("current_passage_id")

        if (state.get("exam_type") == "clat_legal_reasoning"
                and next_passage_id and current_pid
                and next_passage_id != current_pid):
            passage_qs = [(i, d) for i, d in time_per_q.items() if d.get("passage_id") == current_pid]
            if passage_qs:
                updates["passage_performance"] = {
                    "passage_id": current_pid,
                    "passage_chapter": current_q.get("passage_chapter", ""),
                    "passage_section": current_q.get("passage_section", ""),
                    "total_questions": len(passage_qs),
                    "answered": sum(1 for _, d in passage_qs if d["completion_status"] == "answered"),
                    "skipped": sum(1 for _, d in passage_qs if d["completion_status"] == "skipped"),
                    "partial": sum(1 for _, d in passage_qs if d["completion_status"] == "partial"),
                    "rushed": sum(1 for _, d in passage_qs if d["status"] == "rushed"),
                    "struggled": sum(1 for _, d in passage_qs if d["status"] == "struggled"),
                    "avg_time_secs": round(sum(d["actual_secs"] for _, d in passage_qs) / len(passage_qs), 1),
                }
            is_passage_transition = True
        else:
            is_passage_transition = False
            if state.get("passage_performance"):
                updates["passage_performance"] = None

    if is_passage_transition:
        updates["waiting_for_passage_ack"] = True
        updates["is_passage_transition"] = True
        return Command(update=updates, goto="summarization")
    return Command(update=updates, goto="agent")


def cleanup_exam(state: State) -> State:
    """Mark session as COMPLETED when all questions are answered.

    Does NOT trigger correction or deduct credits — that's the frontend's
    job via /end-exam (idempotent). This only sets the status so the
    frontend knows the exam flow is done.
    """
    thread_id = state["thread_id"]

    try:
        from supabase import create_client
        from datetime import datetime, timezone
        supabase = create_client(
            os.getenv("NEXT_PUBLIC_SUPABASE_URL"),
            os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        )
        from lib.supabase_client import with_updated_at
        supabase.table("ExamSession").update(with_updated_at({
            "status": "COMPLETED",
            "endedAt": datetime.now(timezone.utc).isoformat(),
        })).eq("threadId", thread_id).execute()
        print(f"✅ ExamSession marked COMPLETED for thread {thread_id}")
    except Exception as e:
        print(f"⚠️ Failed to update session status: {e}")

    return state

def should_continue(state: State) -> Literal["advance", "tools", "check_completion"]:
    """Determine whether to advance, use tools, or check if exam is done."""
    messages = state["messages"]
    last_message = messages[-1]

    if hasattr(last_message, 'tool_calls') and last_message.tool_calls:
        # Route advance_to_next_question to custom node (no ToolMessage pollution)
        for tc in last_message.tool_calls:
            if tc["name"] == "advance_to_next_question":
                return "advance"
        return "tools"

    return "check_completion"

def check_if_exam_complete(state: State) -> Literal["cleanup", "__end__"]:
    """Check if all questions have been answered using state (no Redis call)."""
    current_index = state.get("current_index", 0)
    total_questions = state.get("total_questions")
    
    # If we have total_questions in state, use it (no Redis call needed)
    if total_questions is not None:
        if current_index >= total_questions - 1 and state.get("current_question") is None:
            # current_question is None means tool returned done=True
            print(f"🎯 Exam complete: {current_index + 1}/{total_questions} questions answered")
            return "cleanup"
        return "__end__"
    
    # Fallback to Redis check (shouldn't happen with preload)
    qp_id = state["qp_id"]
    try:
        qp_key = f"qp:{qp_id}:questions"
        questions = r.json().get(qp_key)
        
        if questions and isinstance(questions, list):
            if current_index >= len(questions) - 1:
                print(f"🎯 Exam complete (fallback): {current_index + 1}/{len(questions)} questions")
                return "cleanup"
        
        return "__end__"
    except Exception as e:
        print(f"❌ Error checking completion: {e}")
        return "__end__"

# === Summarization routing ===
# The running summary used to run as the first node of the student's turn, so on about one turn in
# five the reply waited for it (2.5 to 4 s in the voice tests, docs/decisions/0025). With
# SUMMARY_AFTER_REPLY (default on), the graph goes straight to the agent and the voice loop calls
# update_summary_after_reply() once the reply is out. Off = the old in-turn behaviour.
SUMMARY_AFTER_REPLY = os.getenv("EXAM_SUMMARY_AFTER_REPLY", "1") == "1"


def route_summarization(state: State) -> str:
    """Decide if summarization needed before processing."""
    if not SUMMARY_AFTER_REPLY and should_update_summary(state):
        return "summarize"
    return "agent"


async def update_summary_after_reply(graph, config) -> bool:
    """Bring the running summary up to date after a turn. Returns True if it was updated.

    Same thresholds and node as the in-turn path. The update is written as the `summary_update`
    node, whose only edge is to END, so the checkpoint has no pending step and the next turn starts
    from the top as usual. Callers must not run this concurrently with a turn on the same thread
    (realtime_exam holds its turn_lock), or the turn's checkpoint can overwrite the summary.
    """
    snap = await graph.aget_state(config)
    state = snap.values if snap else None
    if not state or not should_update_summary(state):
        return False
    update = await asyncio.to_thread(summarization_node, state)
    if not update:
        return False
    await graph.aupdate_state(config, update, as_node="summary_update")
    return True


# === Build the React-style graph ===
workflow = StateGraph(State)
workflow.add_node("summarization", summarization_node)
workflow.add_node("agent", agent)
workflow.add_node("advance", advance_question)  # Custom advance node (Command-based, no tool noise)
workflow.add_node("tools", tool_node)
workflow.add_node("check_completion", lambda state: state)  # Pass-through node for routing
workflow.add_node("cleanup", cleanup_exam)
workflow.add_node("summary_update", lambda state: {})  # target of update_summary_after_reply(); never routed to

# Entry point: check if summarization needed first
workflow.add_conditional_edges(
    "__start__",
    route_summarization,
    {"summarize": "summarization", "agent": "agent"}
)
workflow.add_edge("summarization", "agent")

# Agent routing: advance | tools | check_completion
workflow.add_conditional_edges("agent", should_continue)

# Check if exam is complete
workflow.add_conditional_edges("check_completion", check_if_exam_complete)

# Tools go directly back to agent (no process_response needed)
workflow.add_edge("tools", "agent")

# NOTE: "advance" node returns Command(goto="agent"), no explicit edge needed

# After cleanup, end
workflow.add_edge("cleanup", "__end__")
workflow.add_edge("summary_update", "__end__")

# Note: Entry point is handled by __start__ conditional edges above
# Sync graph with in-memory checkpointer for tests/CLI.
# Production callers should use `await get_graph()` (async Redis checkpointer).
from langgraph.checkpoint.memory import MemorySaver
graph = workflow.compile(checkpointer=MemorySaver())

# === Example run ===
if __name__ == "__main__":
    import uuid
    import sys

    # Use a fixed thread ID to continue previous conversation
    fixed_thread_id = "exam_session_1"

    print(f"\n{'='*60}")
    print(f"🎯 Running EXAM MODE")
    print(f"{'='*60}\n")

    # Pre-load first question (optimization - no tool call needed)
    qp_id = "qp1"
    first_question, total_questions = preload_first_question(qp_id)

    if not first_question:
        print("❌ Could not load question paper. Make sure QP is in Redis.")
        exit(1)

    print(f"📋 Loaded QP with {total_questions} questions")
    print("📋 EXAM MODE: Strict, formal, no discussions")

    # Initialize state with pre-loaded question (agent-first greeting)
    state = State(
        messages=[SystemMessage(content="[SESSION_START]")],  # Trigger greeting
        thread_id=fixed_thread_id,
        qp_id=qp_id,
        current_index=0,
        current_question=first_question,  # Pre-loaded!
        total_questions=total_questions,
        exam_started=False,
        duration_minutes=30,
    )

    # Configuration with thread_id for checkpointer
    config = {"configurable": {"thread_id": fixed_thread_id}}

    print(f"Starting new exam session with thread ID: {fixed_thread_id}")

    # Start timing
    start_time = time.time()
    print(f"⏱️  Starting conversation at {time.strftime('%H:%M:%S', time.localtime(start_time))}")

    async def _run_cli():
        g = await get_graph()
        return await g.ainvoke(state, config=config)

    final_state = asyncio.run(_run_cli()) if not asyncio.get_event_loop().is_running() else None
    if final_state is None:
        print("❌ Cannot run CLI inside an existing event loop")
        exit(1)

    # End timing
    end_time = time.time()
    latency = end_time - start_time
    print(f"⏱️  Conversation completed at {time.strftime('%H:%M:%S', time.localtime(end_time))}")
    print(f"📊 Total Response Time: {latency:.3f} seconds ({latency*1000:.1f}ms)")

    print("\n=== CLEAN CONVERSATION ===")
    for msg in final_state["messages"]:
        if isinstance(msg, HumanMessage):
            print(f"👤 STUDENT: {msg.content}")
        elif isinstance(msg, AIMessage):
            # Only show the content, skip tool calls in the output
            if msg.content:  # Only show if there's actual content
                print(f"🤖 AGENT: {msg.content}")
    print("=== End Conversation ===\n")