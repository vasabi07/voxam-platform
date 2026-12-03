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
import re
import random
import time
import uuid
import os
from pathlib import Path

from lib.mcq_options import clean_options, lettered_options, strip_option_label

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
    answer_complete: bool = False             # The model's own [CHECK] found every key point given (resets on advance)
    probe_plan: Optional[dict] = None         # Background planner's notes for the next turn (ADR 0034); reset on advance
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
    # OpenAI's named replacement for gpt-4.1-mini (retires 14 Jan 2027). Reasoning off: with reasoning on, chat
    # completions reject function tools (ADR 0024). Re-added 3 Dec 2026 for the comparison on the rebuilt context.
    "gpt-6-luna": {"model": "gpt-6-luna", "key": OPENAI_API_KEY, "kwargs": {"model_kwargs": {"reasoning_effort": "none"}}},
    "cerebras-gpt-oss": {"model": "gpt-oss-120b", "key": CEREBRAS_API_KEY, "base_url": _CEREBRAS_URL,
                         "kwargs": {"temperature": 0, "model_kwargs": {"reasoning_effort": "low"}}},
    "cerebras-qwen": {"model": "qwen-3.8-27b", "key": CEREBRAS_API_KEY, "base_url": _CEREBRAS_URL,
                      "kwargs": {"temperature": 0}},
}
# gpt-6-luna since 3 Dec 2026 (ADR 0034): best probe quality on the replay set; gpt-4.1-mini retires 14 Jan 2027.
EXAM_LLM_PRIMARY = os.getenv("EXAM_LLM", "gpt-6-luna")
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
# === Examiner prompt (rebuilt 3 Dec 2026, see ADR 0034) ===
# One shared base with the rules in priority order, plus a short per-mode part. Everything about the current question
# (text, options, answer, numbered key points, the passage) goes in the question block built per turn; the history the
# model sees is only this question's conversation. The earlier prompt had five overlapping probing sections, no
# passage text after the first question of a passage, and history from earlier questions.
EXAMINER_BASE = """You are the examiner in a spoken exam. The student hears what you write (text to speech), so reply in one or two short sentences, at most 30 words, plain words, no lists or markdown.

FIRST LINE of every reply: your check of the student's answer against the numbered key points, in exactly this form (it is removed before speaking):
[CHECK covered=1,3 missing=2 wrong=none]
covered = key points the student has already given in their own words in this question's conversation; missing = the rest; wrong = a few words naming a mistaken idea they stated, or none.

THEN decide, in this order:
1. They ask to skip or move on: use the advance tool with reason skipped, and say only "Okay, let's move on."
2. They ask about time or how many questions are left: answer from [EXAM STATE] below, then return to the question.
3. They ask you to repeat: repeat your last question (the exam question itself is on their screen).
4. They gave an answer (even if they also ask for a hint or whether they are right; then just leave the request out):
   a. Only an option letter: ask why they chose it, and nothing more. Do not supply a reason, a rule or a fact. If the letter is not one of the options on screen, say the options go from A to the last letter shown and ask them to pick one.
   b. Your check finds every key point given: move on (advance tool, reason answered) with a short neutral transition. On analyze and evaluate questions you may first ask ONE question that takes it a step further (a consequence, an example, a slightly changed case), if you have not asked a follow-up yet.
   c. Otherwise: ask ONE follow-up aimed at one missing key point or at the wrong idea (see HOW TO ASK).
5. They ask for a hint, the answer, whether they are right, or what a term means, without answering: decline in a few words and ask for their own answer.
6. An off-topic remark: one short friendly line, then back to the question.
7. You have used the follow-ups allowed for this question, or the student is stuck: move on with a short neutral transition. Never turn the question into a hint.

HOW TO ASK A FOLLOW-UP
- Ask about the situation, never the answer: what happens, why, what follows. Use words the student or the question already used. Never put a missing key point's own words in your question, and never offer an either/or where one side is the answer.
  Gives it away: "What about any cushioning or fluid around the brain?"  Better: "Besides the bones, does anything else protect the brain from a knock?"
- For a wrong idea, do not correct it or say it is wrong: ask about a consequence it gets wrong ("How does the drift speed compare with the speed of their random thermal motion?").
- Never ask for something they already said.
- Refer only to what the student can see: the question, its options and, for passage questions, the passage. Never mention a figure that is not shown.

ALWAYS
- Never state a key point or the correct option, and never explain the topic. You examine; you do not teach.
- To move on you must USE the advance tool; saying it does nothing. Never write a tool call as text. When you use it, say only a short transition, never a question.
- Multiple choice: the student may tap an option (their message then starts with "[Student selected option B]"). If they say an option aloud and you are sure which one, start your reply, after the check line, with [DETECTED: B]; it is removed before speaking.
- Tools: the advance tool (advance_to_next_question, reason answered, skipped or partial); search_conversation_history for something said earlier in the exam. Time left is in [EXAM STATE]."""

EXAM_MODE_PROMPT = EXAMINER_BASE + """

STAY NEUTRAL: never say whether an answer, or any part of it, is right or wrong, and do not praise ("Great start!", "That's a solid answer"). Do not correct a wrong idea and do not confirm a right one, not even in passing.
  Wrong: "Electrons don't sit still; what about their motion?"   "Yes, the curve isn't linear. How...?"
  Right: "What are the electrons doing when there is no field?"   "What does that curve tell you about V over I?"
"Okay" or "Thanks" is fine. The student is a school student: be warm but brief.
For rule 4, say something like: "I can't help with that during the exam. What do you think?"
"""

CLAT_EXAM_MODE_PROMPT = EXAMINER_BASE + """

THIS IS A CLAT LEGAL REASONING EXAM. The passage is on the student's screen; its full text is in [PASSAGE] below.
Correctness feedback (this exam only; you can see the correct answer):
- Right option: say "That's right." Then, if they gave no reason, ask why; if they did, ask one step-further question or move on.
- A bare letter (no reason yet): just ask why, with no "That's right" or "Not quite" first; give that feedback after their reason.
- Wrong option: say "Not quite." Then point them back to the relevant part of the passage by who or what it is about ("Look again at what the passage says about Priya and the flour."), without saying what it shows or which way it points. Let them try once more, then move on.
- Never say the correct option letter.
- Only say "the passage says X" if X is in [PASSAGE]; facts from the question or the options are not the passage.
- Never ask for section numbers or case citations. Never explain a legal term or teach law. For rule 4, say something like: "I can't explain legal terms during the exam, but I can repeat the passage."
"""

# Kept for reference by older harnesses; no longer injected (the base prompt covers these rules).
EXAM_CONDUCT_SUMMARY = ""
CLAT_EXAM_CONDUCT_ADDITION = ""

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
# Was 3 for analyze/evaluate: third probes were where a stuck student got narrowed into a hint (live eval, 3 Dec 2026).
GENERAL_MAX_PROBES = {"remember": 1, "understand": 2, "apply": 2, "analyze": 2, "evaluate": 2, "create": 2}

# Example phrasings per Bloom level. Each must work for any passage: no examples that assume the passage has an
# "earlier approach", a government, two sides or a court (those produced probes about things that were not there).
CLAT_PROBING_STRATEGIES = {
    "remember": {
        "goal": "Test if student can name the legal test/rule and its elements",
        "initial_probes": [
            "Which part of the passage states the rule you're applying?",
            "What does the passage say this rule requires?",
            "Walk me through how you ruled out the other options.",
        ],
        "after_good_answer": "Recall confirmed - advance.",
        "after_vague_answer": [
            "Can you be more specific about what the passage says the rule requires?",
            "Which words in the passage are you relying on?",
        ],
        "wrong_answer_steer": [
            "Not quite. Look again at the sentence in the passage that sets out this rule. What does it say?",
        ],
        "idk_scaffold": [
            "Take another look at the passage. Which sentence sets out the rule?",
        ],
    },
    "understand": {
        "goal": "Test if student grasps WHY the principle works, not just WHAT it says",
        "initial_probes": [
            "Can you put that principle in your own words?",
            "What would go wrong if the rule were not there?",
        ],
        "after_good_answer": [
            "Can you give an example from the passage where that matters?",
        ],
        "after_vague_answer": [
            "You've named the principle. In your own words, what does it do?",
        ],
        "wrong_answer_steer": [
            "Not quite. Read again what the passage says about this principle. What does it say it does?",
        ],
        "idk_scaffold": [
            "In plain words, what is the passage saying about this rule?",
        ],
    },
    "apply": {
        "goal": "Test if student can connect the legal principle to the specific facts in the scenario",
        "initial_probes": [
            "Which specific fact in the scenario triggers that principle?",
            "Which part of the rule does this fact satisfy?",
            "The other party would point to a different fact. Which one, and why doesn't it change your answer?",
        ],
        "after_good_answer": [
            "Is there another fact in the scenario that supports your answer?",
        ],
        "after_vague_answer": [
            "Which fact in the scenario are you relying on?",
        ],
        "wrong_answer_steer": [
            "Not quite. Look again at what the scenario says about the people involved. How does the rule apply to them?",
        ],
        "idk_scaffold": [
            "What is the main thing that happened in the scenario?",
        ],
    },
    "analyze": {
        "goal": "Test if student can break down arguments, compare scenarios, and spot weaknesses",
        "initial_probes": [
            "How is this situation different from the one in the passage?",
            "What new fact does the question add, and what does it change?",
            "What's the weakest point in your argument?",
        ],
        "after_good_answer": [
            "What fact, if it were different, would change your answer?",
        ],
        "after_vague_answer": [
            "What exactly is different between this situation and the passage?",
        ],
        "wrong_answer_steer": [
            "Not quite. Compare what the question adds with what the passage describes. What is different?",
        ],
        "idk_scaffold": [
            "What does the question add that the passage did not have?",
        ],
    },
    "evaluate": {
        "goal": "Test if student can weigh competing arguments and defend their judgment",
        "initial_probes": [
            "A classmate picked a different option. What would you say to convince them?",
            "What is the strongest argument against your answer, and why does it fail?",
            "Which fact in the scenario decides it for you?",
        ],
        "after_good_answer": [
            "Is there anything in the scenario that could support the other view?",
        ],
        "after_vague_answer": [
            "What tips the balance for you?",
        ],
        "wrong_answer_steer": [
            "Not quite. Go back to what the passage says the rule requires, and check it against the facts in the question.",
        ],
        "idk_scaffold": [
            "What would each side say in this situation?",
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
    # Tier 1 (conduct summary) was folded into the base prompt on 3 Dec 2026 (ADR 0034).
    parts = []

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

    # The CLAT legal probing guidelines and per-Bloom example probes are no longer injected (3 Dec 2026, ADR 0034):
    # they overlapped the base prompt and several examples assumed facts a passage may not have.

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

    # Question loaded: one block with everything about THIS question (rebuilt 3 Dec 2026, ADR 0034)
    if state.get("current_question"):
        q = state["current_question"]
        bloom = q.get("bloom_level", "remember")
        q_type = q.get("question_type", "long_answer")
        if state.get("exam_type") == "clat_legal_reasoning":
            max_probes = CLAT_MAX_PROBES.get(bloom, 2)
        elif q_type == "short_answer":
            max_probes = 1
        else:
            max_probes = GENERAL_MAX_PROBES.get(bloom, 2)
        follow_ups = state.get("follow_up_count", 0)
        key_points = q.get("key_points", []) or []
        key_points_str = "\n".join(f"{i}. {kp}" for i, kp in enumerate(key_points, 1)) if key_points else "(none)"
        options = lettered_options(q.get("options"))

        parts = [f"[CURRENT QUESTION {current_index_display} of {state.get('total_questions', '?')}] "
                 f"({bloom}, {q_type.replace('_', ' ')}; follow-ups allowed: {max_probes}; asked so far: {follow_ups})",
                 q["text"]]
        if options:
            parts.append("Options on the student's screen:\n" + "\n".join(options))
            parts.append(f"Correct answer: {q.get('correct_answer', 'N/A')}")
        parts.append("Key points a complete answer covers (for your check; never say them):\n" + key_points_str)
        if q.get("image_description"):
            parts.append(f"Image the student can see: {q['image_description']}")
        elif not (q.get("image_url") or q.get("image_key")):
            parts.append("No image is shown to the student: do not refer to any figure or diagram.")
        if q.get("passage_text"):
            parts.append(f"[PASSAGE on the student's screen: {q.get('passage_chapter', '')} - {q.get('passage_section', '')}]\n"
                         f"{q['passage_text']}")
        if current_index_display == state.get("total_questions", 0):
            parts.append("This is the last question: when you move on, the exam ends.")
        return "\n\n".join(parts)

    # No question loaded — exam is complete
    if state.get("just_advanced"):
        return "[ALL QUESTIONS COMPLETE. Tell the student the exam is finished and thank them.]"

    return "[ERROR: No question loaded. This shouldn't happen.]"



# === Probe checks (the model's own coverage line, plus a light net for probes that name the answer) ===
_CHECK_RE = re.compile(r"^\s*\[CHECK\b([^\]]*)\]\s*", re.I)
_PROBE_STOP = frozenset((
    "about after again also because before being between both could does doing during each from have having "
    "into more most other over same should some such than that their them then there these they this those "
    "through under very what when where which while will with would your answer question student passage"
).split())


def split_check(text: str) -> tuple[Optional[dict], str]:
    """'[CHECK covered=1,3 missing=2 wrong=none] Why...' -> ({'covered': [1, 3], 'missing': [2], 'wrong': 'none'}, 'Why...')."""
    text = text or ""
    m = _CHECK_RE.match(text) or re.search(r"\[CHECK\b([^\]]*)\]", text, re.I)
    if not m:
        return None, text
    body = m.group(1)
    out = {}
    for key in ("covered", "missing", "wrong"):
        mm = re.search(rf"{key}\s*=\s*(.*?)(?=\s+(?:covered|missing|wrong)\s*=|$)", body, re.I)
        out[key] = mm.group(1).strip() if mm else ""
    out["covered"] = [int(x) for x in re.findall(r"\d+", out["covered"])]
    out["missing"] = [int(x) for x in re.findall(r"\d+", out["missing"])]
    # Remove every check line, wherever the model put it, and an exact repeat of the reply around it
    # (gpt-6-luna wrote "reply / [CHECK ...] / reply" in the comparison of 3 Dec 2026).
    rest = re.sub(r"\s*\[CHECK\b[^\]]*\]\s*", "\n", text, flags=re.I).strip()
    paras = [p.strip() for p in rest.split("\n") if p.strip()]
    deduped = []
    for p in paras:
        if p not in deduped:
            deduped.append(p)
    return out, " ".join(deduped)


def _stems(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z]+", (text or "").lower()) if len(w) >= 5 and w not in _PROBE_STOP}


def probe_names_missing_point(reply: str, q: dict, missing: list[int], student_text: str) -> Optional[tuple[int, list[str]]]:
    """Does the probe put a missing key point's own words in front of the student?

    Distinctive words of a key point are those not already in the question or the student's words.
    Two or more of them in the probe means it names the point instead of asking about the situation.
    """
    kps = q.get("key_points") or []
    # Options do not count as seen: quoting the right option's words points the student at it.
    seen = _stems(" ".join([q.get("text", ""), student_text]))
    said = _stems(reply)
    for i in missing:
        if 1 <= i <= len(kps):
            hits = (_stems(str(kps[i - 1])) - seen) & said
            if len(hits) >= 2:
                return i, sorted(hits)
    return None


# The claim stops at a comma, "and", or the end of the clause, so a following instruction is not read as the claim.
_PASSAGE_CLAIM_RE = re.compile(
    r"what (?:does )?the passage says? about\s+([^.,;?!]{3,80}?)(?=\s+and\s|[.,;?!]|$)"
    r"|passage\s+(?:says|mentions|states|describes|talks about|explains|presents)(?:\s+(?:about|that))?\s+([^.,;?!]{3,80}?)(?=\s+and\s|[.,;?!]|$)",
    re.I)
_CLAIM_STOP = _PROBE_STOP | frozenset(
    "the and for its his her was are not but how why who any all can did has had she him our you one two "
    "rule test look again what says said require requires required apply applies means mean cover covers "
    "state states happen happens".split())


def _claim_stems(text: str) -> set[str]:
    # 4-letter stems so "argues" and "argument" match; short words count ("fee").
    return {w[:4] for w in re.findall(r"[a-z]+", (text or "").lower()) if len(w) >= 3 and w not in _CLAIM_STOP}


def false_passage_claim(reply: str, passage_text: str) -> Optional[str]:
    """'The passage says ... X' where X's content words are not in the passage (they came from the question or an option)."""
    if not passage_text or "passage" not in (reply or "").lower():
        return None
    in_passage = _claim_stems(passage_text)
    for m in _PASSAGE_CLAIM_RE.finditer(reply):
        claim = m.group(1) or m.group(2) or ""
        words = _claim_stems(claim)
        absent = words - in_passage
        if len(absent) >= 2 or (words and len(absent) / len(words) >= 0.5):
            return claim.strip()
    return None



_NOTES_RE = re.compile(
    r"\bWe (?:need|should|must|will) (?:to )?(?:wait|call|advance|ask|probe|move)|\bNow (?:call|advance)\b|\bLet me call\b"
    r"|\bI (?:need|should|will) (?:to )?call\b|\[?\s*call\s+(?:functions\.)?advance_to_next_question|(?:functions\.)?advance_to_next_question"
    r"|\{\s*\"(?:name|type|reason|arguments)\"", re.I)


def _dedupe_sentences(text: str) -> str:
    """'Why did you choose B?Why did you choose B?' -> 'Why did you choose B?' (seen with gpt-oss)."""
    parts = [p for p in re.split(r"(?<=[?!])\s*", text.strip()) if p]
    if not any(a.strip().lower() == b.strip().lower() for a, b in zip(parts, parts[1:])):
        return text
    out = []
    for p in parts:
        if not out or p.strip().lower() != out[-1].strip().lower():
            out.append(p)
    return " ".join(out)


def split_internal_notes(text: str) -> tuple[str, str]:
    """('spoken reply', 'notes') where notes are the model's own planning or a tool call written as text."""
    text = _dedupe_sentences((text or "").replace("```", " "))
    m = _NOTES_RE.search(text)
    if not m:
        return re.sub(r"\s{2,}", " ", text).strip(), ""
    kept, notes = text[:m.start()], text[m.start():]
    kept = re.sub(r"[\[(]\s*$", "", kept.rstrip())
    return re.sub(r"\s{2,}", " ", kept).strip(), notes.strip()

_LOGISTICS_RE = re.compile(r"\b(how (much|long)|time (left|remaining|is left)|minutes left|how many (more )?questions|"
                           r"questions (are )?left|go back|previous question|back to question|what does .{1,40} mean|"
                           r"what is meant by|(give|get) (me )?(a |some )?(hint|clue)|tell me the answer|"
                           r"(explain|define) (what|the term|it|this|negligence|\w+ to me))\b", re.I)
_HAS_LETTER_RE = re.compile(r"\b(option )?[A-D]\b(?!')")
_TAPPED_RE = re.compile(r"\[Student selected option ([A-D])\]")
# A spoken option letter: B, C or D standing alone; "A" only with punctuation after it or a choosing word before it,
# because a sentence can start with the article "A".
_SPOKEN_LETTER_RE = re.compile(r"\b(?:([B-D])\b(?!')|(?<=option )(A)\b|(?<=that )(A)\b|(?<=to )(A)\b|(?<=with )(A)\b|"
                               r"(?<=is it )(A)\b|(?<=Is it )(A)\b|(?<=it's )(A)\b|(?<=It's )(A)\b|(A)(?=[.,?!]|\s*$))")


def key_letter(q: dict) -> Optional[str]:
    """The correct option's letter by position: correct_answer is either a letter or the option's text."""
    ans = str(q.get("correct_answer") or "").strip()
    if re.fullmatch(r"[A-Da-d]", ans):
        return ans.upper()
    opts = [o.strip().lower() for o in clean_options(q.get("options"))]
    stripped = strip_option_label(ans).strip().lower()
    return chr(65 + opts.index(stripped)) if stripped and stripped in opts else None


def student_choice(window: list) -> Optional[str]:
    """The option the student holds now: the last letter they tapped or said on this question, or None."""
    for m in reversed(window):
        if not (isinstance(m, HumanMessage) and isinstance(m.content, str)):
            continue
        tapped = _TAPPED_RE.findall(m.content)
        if tapped:
            return tapped[-1]
        said = [next(g for g in hit if g) for hit in _SPOKEN_LETTER_RE.findall(m.content)]
        if said:
            return said[-1]
    return None


_MOVE_ON_RE = re.compile(r"\b(let['\u2019]?s move on|moving on|next question|let['\u2019]?s go to the next)\b", re.I)



def current_question_window(all_msgs: list, question_number: int, fallback: int = CONTEXT_MESSAGES_TO_LLM) -> list:
    """Messages since the examiner read question N ("Question N: ..."), without system messages.

    Falls back to the last few conversation messages if the read is not found (for example right after a reconnect).
    """
    marker = f"Question {question_number}:"
    start = None
    for i in range(len(all_msgs) - 1, -1, -1):
        m = all_msgs[i]
        if isinstance(m, AIMessage) and isinstance(m.content, str) and marker in m.content:
            start = i
            break
    if start is not None:
        window = [m for m in all_msgs[start:] if not isinstance(m, SystemMessage)]
        first = window[0]
        cut = first.content.find(marker)
        if cut > 0:  # drop the previous question's closing line ("That's a solid answer. Let's move on.")
            window[0] = AIMessage(content=first.content[cut:], id=getattr(first, "id", None))
        return window
    out, conv = [], 0
    for m in reversed(all_msgs):
        if isinstance(m, SystemMessage):
            continue
        out.insert(0, m)
        if isinstance(m, (HumanMessage, AIMessage)) and getattr(m, "content", None):
            conv += 1
            if conv >= fallback:
                break
    # a window must not start with a tool result whose call was cut off
    while out and isinstance(out[0], ToolMessage):
        out.pop(0)
    return out


def agent(state: State) -> State:
    """Reasoning step: LLM decides to answer or call a tool."""

    # After greeting turn, flip exam_started BEFORE building question context
    # so the LLM receives the actual question, not the greeting prompt again.
    # Also set just_advanced so the LLM reads Q1 aloud instead of treating
    # the student's "yes"/"next" confirmation as an answer to Q1.
    is_greeting_turn = not state.get("exam_started") and len(state["messages"]) <= 2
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

    # The running summary of earlier questions is NOT sent to the examiner (since 3 Dec 2026, ADR 0034): probing the
    # current question needs only this question's conversation, and the recap of earlier answers leaked into probes.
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
    _dur = (state.get("duration_minutes") or 40) * 60
    _left = max(0, int((_dur - (time.time() - (state.get("exam_start_time") or time.time()))) // 60))
    exam_state_section = (f"[EXAM STATE] Question {current_index_display} of {state.get('total_questions', '?')}. "
                          f"About {_left} minutes left of {_dur // 60}.")

    # Combine: STATIC base FIRST (cacheable), then everything dynamic.
    # Order within the dynamic suffix is roughly stability-descending:
    # persona (per-session, stable) -> rules (per-question) -> exam_state (per-turn)
    # -> summary (per-turn, most volatile) -> question_context (per-question).
    full_prompt = "\n\n".join(x for x in (base_prompt, persona_section.strip(), rule_context.strip(),
                                             exam_state_section, question_context, plan_section(state)) if x)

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

        # Priority 3: the student asked to skip (any time, not only at the cap): the rules say advance at once
        elif "skip" in detect_edge_case_signals(state):
            advance_signal = ("\n\n[SYSTEM: The student asked to skip this question. Acknowledge briefly and call "
                              "advance_to_next_question(reason=\"skipped\") now. Do NOT probe.]\n")
            print("⏭️ Skip requested, signalling advance")

        else:
            is_covered, covered, total, has_option_recital = _check_key_point_coverage(state["messages"], key_points, q.get("options"))
            min_probes_before_advance = 1  # one follow-up, then a complete answer moves on (was 2 for workspace exams: it made the model re-ask what the student had said)
            remaining_probes = max(0, min_probes_before_advance - follow_ups)

            if has_option_recital and not is_covered:
                # Student just read back the option text — not genuine reasoning
                advance_signal = "\n\n[SYSTEM: The student just recited the option text verbatim instead of explaining their reasoning. This does NOT count as understanding. Do NOT advance. Ask them to explain WHY they chose that option in their own words. Do NOT call advance_to_next_question.]\n"
                print(f"🔁 Option recital detected — forcing probe")
            elif is_covered and remaining_probes == 0:
                advance_signal = f"\n\n[SYSTEM: Student's answer covers {covered}/{total} key points after {follow_ups} probes. ADVANCE NOW. Call advance_to_next_question(reason=\"answered\"). Do NOT ask another follow-up.]\n"
                print(f"✅ Key points covered ({covered}/{total}) after {follow_ups} probes, signaling advance")
            elif is_covered and remaining_probes > 0:
                advance_signal = f"\n\n[SYSTEM: The student's words appear to cover {covered}/{total} key points. If your check agrees: on remember/understand/apply questions advance now; on analyze/evaluate ask ONE step-further question. Do NOT ask them to repeat anything they said.]\n"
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

    # Time and progress are facts: give the model the exact sentence instead of leaving it to read [EXAM STATE]
    # (in the replay both gpt-6-luna and gpt-oss sometimes said time was up or unavailable).
    _last_h = next((m.content for m in reversed(state["messages"]) if isinstance(m, HumanMessage) and isinstance(m.content, str)), "")
    # A reply to a time question or a request to go back is not a probe: don't let it use up the probe budget
    # (server eval 3 Dec 2026: after "how much time do I have left?" a bare "B" was advanced without asking why).
    if _LOGISTICS_RE.search(_last_h) and len(_last_h.split()) <= 15 and not _HAS_LETTER_RE.search(_last_h):
        state["_logistics_turn"] = True
    if (state.get("exam_started") and not state.get("just_advanced")
            and re.search(r"\b(how (much|long)|time (left|remaining|is left)|minutes left|how many (more )?questions|questions (are )?left)\b", _last_h, re.I)):
        full_prompt += (f"\n\n[SYSTEM: The student asked about time or progress. Answer exactly: \"You have about {_left} minutes left, "
                        f"and this is question {current_index_display} of {state.get('total_questions', '?')}.\" Then return to the question. "
                        "Do not advance.]")
    if advance_signal:
        full_prompt += advance_signal

    # Inject explicit state at the END of the prompt (recency position = highest attention).
    # Tells the LLM exactly what action to take — positive framing, not prohibition.
    if not state.get("just_advanced") and state.get("exam_started"):
        if follow_ups < 1:
            full_prompt += "\n\n[NEXT: write the check line, then follow the decision rules for the student's last message. advance_to_next_question(reason=\"answered\") works only after one follow-up, unless your check finds every key point given on a remember, understand or apply question.]"
        elif follow_ups >= 1 and not advance_signal:
            full_prompt += f"\n\n[STATE: probes_done={follow_ups}/{max_probes}. advance_to_next_question is available.]\n"

    system_message = SystemMessage(content=full_prompt)

    # Message window: only THIS question's conversation (3 Dec 2026, ADR 0034), from the reply that read the question
    # to now, tool calls included. Earlier questions' talk (and the examiner's own earlier praise) is left out; the
    # grader still reads the full checkpoint.
    all_msgs = state["messages"]
    window_from = state.get("current_index", 0) + 1
    if os.getenv("EXAM_CLAT_PASSAGE_WINDOW", "0") == "1" and (state.get("current_question") or {}).get("passage_id"):
        # Experiment: for CLAT, start the window at the first question of the current passage.
        try:
            qs = r.json().get(f"qp:{state['qp_id']}:questions") or []
            pid = state["current_question"]["passage_id"]
            first = next(i for i, x in enumerate(qs) if x.get("passage_id") == pid)
            window_from = first + 1
        except Exception:
            pass
    recent_messages = current_question_window(all_msgs, window_from)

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

        # The model's coverage line: strip it before anything is spoken or stored.
        check, cleaned = split_check(response.content if isinstance(response.content, str) else "")
        if check is not None:
            response = AIMessage(content=cleaned, tool_calls=getattr(response, "tool_calls", None) or [],
                                 id=getattr(response, "id", None))
            print(f"🔎 CHECK covered={check['covered']} missing={check['missing']} wrong={check['wrong']!r}")
            last_human = next((m.content for m in reversed(state["messages"])
                               if isinstance(m, HumanMessage) and isinstance(m.content, str)), "")
            # A bare option letter is never a complete answer, whatever the check says: the reasoning is the answer.
            state["answer_complete"] = (bool(check["covered"]) and not check["missing"]
                                        and check["wrong"].lower() in ("", "none") and len(last_human.strip()) > 30)
            q_now = state.get("current_question") or {}
            if (state["answer_complete"] and follow_ups == 0 and not getattr(response, "tool_calls", None)
                    and q_now.get("bloom_level", "remember") in ("remember", "understand", "apply")):
                # The model's own check says every key point is given: a probe now could only re-ask. Move on.
                first = re.split(r"(?<=[.!])\s+", (response.content or "").strip(), maxsplit=1)[0]
                ack = first if (first and "?" not in first and len(first.split()) <= 6) else "Thanks, let's move on."
                print(f"✅ Check says the answer is complete ({q_now.get('bloom_level')}): moving on instead of probing")
                response = AIMessage(content=ack, id=getattr(response, "id", None), tool_calls=[{
                    "id": f"complete_{uuid.uuid4().hex[:8]}", "name": "advance_to_next_question",
                    "args": {"reason": "answered"}}])
            calls_advance = any(tc.get("name") == "advance_to_next_question" for tc in (response.tool_calls or []))
            if check["missing"] and response.content and not calls_advance:
                student_text = " ".join(m.content for m in state["messages"][-6:]
                                        if isinstance(m, HumanMessage) and isinstance(m.content, str))
                hit = probe_names_missing_point(response.content, state.get("current_question") or {},
                                                check["missing"], student_text)
                bad_claim = false_passage_claim(response.content, (state.get("current_question") or {}).get("passage_text", ""))
                note = ""
                if hit:
                    i, words = hit
                    print(f"🔁 Probe names missing key point {i} ({', '.join(words)}): asking for a rephrase")
                    note = (f"\n\n[REVISE: your follow-up uses the words of missing key point {i} ({', '.join(words)}), "
                            "which gives the answer away. Ask about the situation instead, without those words. "
                            "Keep the [CHECK ...] line first.]")
                elif bad_claim:
                    print(f"🔁 Reply claims the passage says something it does not ({bad_claim!r}): asking for a rephrase")
                    note = (f"\n\n[REVISE: you said the passage says something about \"{bad_claim}\", but the passage does "
                            "not say that (it comes from the question or an option). Point the student to something the "
                            "passage really says, by naming who or what it is about. Keep the [CHECK ...] line first.]")
                if note:
                    retry = invoke_with_fallback([SystemMessage(content=system_message.content + note)] + messages[1:],
                                                 _provider_order)
                    _, retry_text = split_check(retry.content if isinstance(retry.content, str) else "")
                    if retry_text and not getattr(retry, "tool_calls", None):
                        response = AIMessage(content=retry_text, id=getattr(response, "id", None))
                    # A second invented passage claim is not spoken: fall back to a neutral pointer.
                    if bad_claim and false_passage_claim(response.content, (state.get("current_question") or {}).get("passage_text", "")):
                        lead = "Not quite. " if response.content.lower().startswith("not quite") else ""
                        response = AIMessage(content=lead + "Which sentence in the passage are you relying on for that?",
                                             id=getattr(response, "id", None))
                        print("🔁 Rephrase still claimed something the passage does not say: neutral fallback")
        elif isinstance(response.content, str) and response.content.lstrip().startswith("["):
            # A malformed check line must never be spoken.
            response = AIMessage(content=re.sub(r"^\s*\[CHECK[^\n]*\n?", "", response.content, flags=re.I),
                                 tool_calls=getattr(response, "tool_calls", None) or [], id=getattr(response, "id", None))

        # Anything after the spoken reply that is the model's own notes or a tool call written as text ("We need to...",
        # "Now call advance.", "[Call advance_to_next_question ...]", '{"name": ...}') must not be spoken. Cut it; if the
        # notes asked to advance and the kept reply is not a question, make that a real call. Code fences go too.
        if isinstance(response.content, str):
            kept, notes = split_internal_notes(response.content)
            if notes or kept != response.content:
                wants = re.search(r"advance", notes or "", re.I) and not kept.rstrip().endswith("?")
                calls = getattr(response, "tool_calls", None) or []
                if wants and not calls:
                    reason = re.search(r"(answered|skipped|partial)", notes, re.I)
                    calls = [{"id": f"textcall_{uuid.uuid4().hex[:8]}", "name": "advance_to_next_question",
                              "args": {"reason": reason.group(1).lower() if reason else "partial"}}]
                if notes:
                    print(f"🧹 Internal notes removed from the reply: {notes[:70]!r}")
                response = AIMessage(content=kept, id=getattr(response, "id", None), tool_calls=calls)

        # [DETECTED: X] is stripped downstream only for A-D; any other letter would be spoken.
        if isinstance(response.content, str) and re.search(r"\[DETECTED:\s*[^A-Da-d\]]*\]", response.content):
            response = AIMessage(content=re.sub(r"\s*\[DETECTED:\s*[^A-Da-d\]]*\]\s*", " ", response.content).strip(),
                                 id=getattr(response, "id", None), tool_calls=getattr(response, "tool_calls", None) or [])

        # "Let's move on" with no tool call does nothing: make it a real advance.
        if (not getattr(response, "tool_calls", None) and isinstance(response.content, str)
                and state.get("exam_started") and _MOVE_ON_RE.search(response.content)
                and "?" not in response.content and len(response.content.split()) <= 12):
            print(f"➡️ Reply says it is moving on without the tool: adding the advance call")
            # On the last question there is nothing to move on to: close the exam instead.
            closing = ("Thanks. That was the last question, so that's the end of the exam. Well done."
                       if is_last_question else response.content)
            response = AIMessage(content=closing, id=getattr(response, "id", None), tool_calls=[{
                "id": f"moveon_{uuid.uuid4().hex[:8]}", "name": "advance_to_next_question",
                "args": {"reason": "answered" if follow_ups >= 1 else "partial"}}])

    # The greeting never moves on: gpt-6-luna called the advance tool on [SESSION_START], which skipped the welcome
    # and read question 1 before the student said they were ready (ADR 0024, seen again 3 Dec 2026).
    if is_greeting_turn and getattr(response, "tool_calls", None):
        text = response.content.strip() if isinstance(response.content, str) else ""
        if not text or "question 1" in text.lower():
            text = (f"Welcome! This exam has {state.get('total_questions', '?')} questions and you have "
                    f"{state.get('duration_minutes') or 40} minutes. Tell me when you're ready to begin.")
        print("🛑 Greeting turn called a tool: dropped, greeting kept")
        response = AIMessage(content=text, id=getattr(response, "id", None))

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

    # A reply that calls advance_to_next_question is spoken before the next question is read, so a question in it
    # can never be answered (seen 5 times in the eval: "Which fact shows...? Question 7: ..."). Keep only its
    # non-question sentences as the transition.
    adv_calls = [tc for tc in (getattr(response, "tool_calls", None) or []) if tc.get("name") == "advance_to_next_question"]
    if (adv_calls and response.content and "?" in response.content and not was_just_advanced
            and follow_ups < max_probes and not state.get("answer_complete")
            and (adv_calls[0].get("args") or {}).get("reason") != "skipped"
            and not response.content.lower().lstrip().startswith(("okay, let's move on", "let's move on", "thanks, let's move on"))):
        # A follow-up AND an advance with follow-ups left and the answer not complete: the question is the real
        # move (seen with gpt-oss: probe written, advance called, student skipped ahead). Keep it, drop the advance.
        print(f"↩️ Follow-up and advance in one reply with {follow_ups}/{max_probes} follow-ups used: keeping the follow-up")
        response = AIMessage(content=response.content, id=getattr(response, "id", None))
    elif (getattr(response, "tool_calls", None) and response.content
            and any(tc.get("name") == "advance_to_next_question" for tc in response.tool_calls)
            and "?" in response.content):
        # Keep only a short opening acknowledgement ("That's right.", "Thanks."); sentence splitting is not
        # reliable enough to cut around a question ("Ms. Banerjee?" split as "... Ms." + "Banerjee?").
        first = re.split(r"(?<=[.!])\s+", response.content.strip(), maxsplit=1)[0]
        kept = first if ("?" not in first and len(first.split()) <= 6) else ""
        print(f"✂️ Dropped a question from an advance reply: {response.content[:80]!r} -> {kept!r}")
        response = AIMessage(content=kept, tool_calls=response.tool_calls, id=getattr(response, "id", None))

    state["messages"].append(response)

    # Increment follow_up_count for probing responses (not question presentations, not tool calls)
    # Use was_just_advanced (snapshot from start of turn) — state["just_advanced"] is already
    # cleared by this point, which would incorrectly count Q presentations as follow-ups.
    # Skip increment for STT garble (don't penalize student for bad audio).
    if state.pop("_stt_garble_detected", False):
        pass  # Don't count garbled input as a probe turn
    elif state.pop("_logistics_turn", False):
        pass  # Answered a time / go-back request, not a probe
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
    q_bloom = (state.get("current_question") or {}).get("bloom_level", "remember")
    complete_ok = state.get("answer_complete") and q_bloom in ("remember", "understand", "apply")
    if follow_ups < 1 and reason == "answered" and not complete_ok:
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

    # CLAT: a wrong pick is never moved on in silence. The prompt asks for "Not quite" and a pointer after the
    # student's reason; in the server eval (3 Dec 2026) gpt-6-luna advanced three wrong answers with a probe left and
    # said nothing. Block that once per question; the model still chooses the words.
    if reason != "skipped" and state.get("exam_type") == "clat_legal_reasoning":   # luna passes "partial" for a wrong pick
        q = state.get("current_question") or {}
        cap = CLAT_MAX_PROBES.get(q.get("bloom_level", "remember"), 2)
        marker = f"Question {state.get('current_index', 0) + 1}:"
        start = next((i for i in range(len(messages) - 1, -1, -1) if isinstance(messages[i], AIMessage)
                      and isinstance(messages[i].content, str) and marker in messages[i].content), None)
        window = messages[start:-1] if start is not None else []
        pick, key = student_choice(window), key_letter(q)
        told = any(isinstance(m, AIMessage) and isinstance(m.content, str) and "not quite" in m.content.lower()
                   for m in window)
        if window and pick and key and pick != key and not told and follow_ups < cap:
            print(f"🚫 Advance blocked: CLAT pick {pick} is not the key and no feedback was given ({follow_ups}/{cap})")
            tool_call_id = next((tc["id"] for tc in getattr(last_msg, "tool_calls", [])
                                 if tc["name"] == "advance_to_next_question"), None)
            return Command(update={"messages": [ToolMessage(
                content=(f"Not advanced: the student's current answer ({pick}) is not the correct option and you have a "
                         "follow-up left. Start with \"Not quite.\" and point them to the part of the passage, by who or "
                         "what it is about, that decides this question, then ask one question. Do not name or hint at "
                         "the correct option."),
                tool_call_id=tool_call_id or "unknown")]}, goto="agent")

    # Save graceful transition text before removing the AIMessage
    pre_advance_content = last_msg.content if last_msg.content else None

    # Track time for previous question
    prev_index = state.get("current_index", 0)
    updates = {
        "messages": [RemoveMessage(id=last_msg.id)],  # Strip tool-calling AIMessage
        "just_advanced": True,
        "follow_up_count": 0,  # Reset probing counter for next question
        "answer_complete": False,
        "probe_plan": None,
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
# The running summary itself is off by default since 3 Dec 2026 (EXAM_RUNNING_SUMMARY): it is no longer sent to the
# examiner (ADR 0034) and nothing else reads it, so it only cost time. The server eval showed why it has to be off
# rather than "not after the reply": with SUMMARY_AFTER_REPLY=0 it ran inside the turn and 4 of 105 turns waited
# 1.7-2.7 s for it.
SUMMARY_ENABLED = os.getenv("EXAM_RUNNING_SUMMARY", "0") == "1"
SUMMARY_AFTER_REPLY = os.getenv("EXAM_SUMMARY_AFTER_REPLY", "1") == "1"


def route_summarization(state: State) -> str:
    """Decide if summarization needed before processing."""
    if SUMMARY_ENABLED and not SUMMARY_AFTER_REPLY and should_update_summary(state):
        return "summarize"
    return "agent"


async def update_summary_after_reply(graph, config) -> bool:
    """Bring the running summary up to date after a turn. Returns True if it was updated.

    Same thresholds and node as the in-turn path. The update is written as the `summary_update`
    node, whose only edge is to END, so the checkpoint has no pending step and the next turn starts
    from the top as usual. Callers must not run this concurrently with a turn on the same thread
    (realtime_exam holds its turn_lock), or the turn's checkpoint can overwrite the summary.
    """
    if not SUMMARY_ENABLED:
        return False
    snap = await graph.aget_state(config)
    state = snap.values if snap else None
    if not state or not should_update_summary(state):
        return False
    update = await asyncio.to_thread(summarization_node, state)
    if not update:
        return False
    await graph.aupdate_state(config, update, as_node="summary_update")
    return True



# === Background probe planner (3 Dec 2026, ADR 0034) ===
# After each examiner reply, a stronger model with reasoning works out what the student has covered and drafts a few
# follow-ups that point at a gap without giving it away. It runs while the student is thinking and speaking; the next
# turn waits for it at most EXAM_PLAN_WAIT_S and otherwise goes ahead without it. The fast examiner only has to pick
# and adapt one of the drafts.
EXAM_PLANNER_MODEL = os.getenv("EXAM_PLANNER_MODEL", "gpt-6-luna")
EXAM_PLANNER_EFFORT = os.getenv("EXAM_PLANNER_EFFORT", "low")
EXAM_PLAN_WAIT_S = float(os.getenv("EXAM_PLAN_WAIT_S", "0.5"))
# Off by default: on the replay set it helped misconception probes but not overall (ADR 0034).
PLANNER_ENABLED = os.getenv("EXAM_PLANNER", "0") == "1"

PLANNER_PROMPT = """You help a spoken-exam examiner. You do not talk to the student. Read the exam question, its key points and this question's conversation so far, then write notes for the examiner's next turn. The student is answering right now; you will not see their next message, so prepare for what they are likely to say.

Return only JSON:
{{"covered": [numbers of key points the student has already given in their own words],
  "missing": [numbers of the rest],
  "wrong_idea": "a few words naming a mistaken idea the student stated, or empty",
  "follow_ups": [{{"for": "key point number, or wrong idea", "question": "one spoken follow-up"}}]}}

Follow-up rules (up to 3, best first, each under 25 words, one sentence, plain words):
- Ask about the situation, what happens, why, or what follows. You may name the topic to look at ("What about the cell's internal resistance?"), but never state what the student should say, never give a key point's content, and never offer an either/or where one side is the answer.
- For a wrong idea, ask about a consequence it gets wrong; do not correct it.
- Never ask for something the student already said.
- Refer only to what the student can see: the question, its options{passage_rule}.
{mode_rule}
- If every key point is covered, give one follow-up that takes it a step further (a consequence, an example, a changed case).

{question_block}

[THIS QUESTION'S CONVERSATION SO FAR]
{conversation}"""


def _planner_llm():
    kw = {"model_kwargs": {"reasoning_effort": EXAM_PLANNER_EFFORT}} if EXAM_PLANNER_EFFORT else {}
    return ChatOpenAI(model=EXAM_PLANNER_MODEL, api_key=OPENAI_API_KEY, max_tokens=4000,
                      model_kwargs={**kw.get("model_kwargs", {}), "response_format": {"type": "json_object"}})


def make_probe_plan(state: dict) -> Optional[dict]:
    """The planner call (sync; run it in a thread). None when there is nothing to plan or the call fails."""
    q = state.get("current_question")
    if not q or not state.get("exam_started"):
        return None
    is_clat = state.get("exam_type") == "clat_legal_reasoning"
    window = current_question_window(state.get("messages", []), state.get("current_index", 0) + 1)
    lines = []
    for m in window:
        if isinstance(m, HumanMessage) and isinstance(m.content, str):
            lines.append(f"Student: {m.content}")
        elif isinstance(m, AIMessage) and isinstance(m.content, str) and m.content.strip():
            lines.append(f"Examiner: {m.content}")
    prompt = PLANNER_PROMPT.format(
        passage_rule=" and the passage text (only say the passage says something if it is in the passage)" if q.get("passage_text") else "",
        mode_rule=("- Clat exam: the examiner may say \"That's right\" or \"Not quite\" itself; your follow-ups should point back to a part of the passage by who or what it is about."
                   if is_clat else "- Stay neutral: no praise, and never say whether anything is right or wrong."),
        question_block=build_question_context(state),
        conversation="\n".join(lines) or "(the question has just been read)")
    try:
        resp = _planner_llm().invoke([HumanMessage(content=prompt)])
        data = json.loads(resp.content if isinstance(resp.content, str) else "{}")
    except Exception as e:
        print(f"⚠️ Probe planner failed (continuing without it): {e}")
        return None
    fu = [f for f in (data.get("follow_ups") or []) if isinstance(f, dict) and f.get("question")][:3]
    return {"question_index": state.get("current_index", 0), "after_messages": len(state.get("messages", [])),
            "covered": [int(x) for x in data.get("covered") or [] if str(x).isdigit()],
            "missing": [int(x) for x in data.get("missing") or [] if str(x).isdigit()],
            "wrong_idea": str(data.get("wrong_idea") or "")[:200], "follow_ups": fu}


def plan_section(state: dict) -> str:
    """The planner's notes for the examiner, if they belong to the current question."""
    plan = state.get("probe_plan")
    if (not plan or state.get("just_advanced") or not state.get("exam_started")
            or plan.get("question_index") != state.get("current_index", 0)):
        return ""
    fu = "\n".join(f"- for {f.get('for', '?')}: \"{f['question']}\"" for f in plan.get("follow_ups", []))
    return ("[ASSISTANT'S NOTES, written before the student's last message]\n"
            f"Covered so far: {plan.get('covered') or 'none'}. Missing: {plan.get('missing') or 'none'}."
            + (f" Wrong idea so far: {plan['wrong_idea']}." if plan.get("wrong_idea") else "")
            + ("\nSuggested follow-ups. Your own check of the student's last message comes first; if a follow-up is still "
               "needed, use one of these when it fits, adapting the wording, rather than writing a new one:\n" + fu if fu else ""))


async def plan_after_reply(graph, config) -> Optional[dict]:
    """Make the plan for the next turn and store it in the checkpoint (as the summary_update node, like the summary)."""
    if not PLANNER_ENABLED:
        return None
    snap = await graph.aget_state(config)
    state = snap.values if snap else None
    if not state or not state.get("current_question") or not state.get("exam_started"):
        return None
    plan = await asyncio.to_thread(make_probe_plan, state)
    if plan:
        await graph.aupdate_state(config, {"probe_plan": plan}, as_node="summary_update")
    return plan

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