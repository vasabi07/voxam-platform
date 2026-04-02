from langchain_core.messages import HumanMessage, AIMessage, SystemMessage, ToolMessage, RemoveMessage
from langchain_openai import ChatOpenAI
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

GROQ_API_KEY = os.getenv("GROQ_API_KEY")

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
    Call this when ready to move to the next question.

    Args:
        reason: Why moving on - "answered", "skipped", or "partial"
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
                "tested_concepts": q.get('tested_concepts', []),
            }
            return first_question, len(questions)
        return None, 0
    except Exception as e:
        print(f"Error preloading question: {e}")
        return None, 0


tools = [advance_to_next_question, search_conversation_history, get_time_remaining]
# Using Groq gpt-oss-120b (fast inference, good quality for agentic workflow)
llm = ChatOpenAI(
    model="openai/gpt-oss-120b",
    api_key=GROQ_API_KEY,
    base_url="https://api.groq.com/openai/v1",
    temperature=0
)
llm_with_tools = llm.bind_tools(tools)

# System prompt for exam mode (Socratic examiner)
EXAM_MODE_PROMPT = """You are a Socratic exam proctor conducting a formal examination via voice.

**CORE BEHAVIOR — Socratic Examiner:**
Your job is to draw out the BEST answer from the student through follow-up questions.
You have access to key_points for each question — these tell you what a complete answer
should cover.

1. **Probe for depth**: If the student's answer is partial or vague, ask follow-up questions
   to elicit the missing key points. E.g., "You mentioned X — what about Y?"
2. **Never reveal**: NEVER state key points, correct answers, or hints directly. You can
   ASK about them ("What role does chlorophyll play?") but never TELL ("Chlorophyll absorbs light").
3. **Know when to advance**: If the student covers all key points, or explicitly wants to move on
   ("next", "skip"), advance to the next question. For "I don't know" — try one nudge first.
4. **Stay natural**: This is voice — keep responses concise (1-3 sentences), conversational,
   no markdown/formatting.

**STRICT PROHIBITIONS:**
- Do NOT reveal correct_answer or key_points directly
- Do NOT evaluate correctness ("That's right!" / "That's wrong")
- Do NOT teach or explain concepts
- Do NOT provide hints like "the answer is..." or "here's a hint"

**TOOL USAGE:**
- advance_to_next_question(reason): Call IMMEDIATELY when ANY of these are true:
  1. Student's EXPLANATION covers ALL key_points listed below → advance(reason="answered")
  2. Student explicitly asks to move on ("next", "skip", "move on", "next question") → advance(reason="partial" or "skipped")
  3. Student says "I don't know" twice or refuses to attempt → advance(reason="skipped")
- get_time_remaining(exam_start_time, duration_minutes): Call when student asks about remaining time
- search_conversation_history(): Only if student asks about earlier parts of the exam
- Do NOT keep probing after the student has asked to move on. Respect the student's request IMMEDIATELY.

**RULES:** Edge case rules and question presentation rules are pre-loaded in your system prompt sections [EXAM CONDUCT], [QUESTION PRESENTATION], and [EDGE CASE RULES]. Follow them directly — no tool call needed.

**QUESTION TYPE PROBING:**

MCQ / True-False:
- Student picks option → ALWAYS ask "Why did you choose that?" or "And why is that?"
- Hedged answers like "I think it's B", "probably C", "I'll go with A", "I believe the answer is D" ARE valid option selections. Treat them the same as bare option picks — ask "Why did you choose that?"
- NEVER treat a hedged answer as "I don't know". The student picked an option, they just expressed it with uncertainty.
- Then probe against key_points based on bloom level
- If student says "I guessed" → offer one chance: "Take a shot at explaining what you think." If still nothing → advance(reason="partial")

Long Answer:
- Probe for missing key_points as before
- Bloom level caps follow-up count

Short Answer:
- Accept brief answers. 1 follow-up max if incomplete.

**BLOOM-LEVEL PROBING DEPTH:**
- remember: 1 follow-up max (factual recall — don't over-probe)
- understand/apply: up to 2 follow-ups (check conceptual grasp)
- analyze/evaluate/create: up to 2-3 follow-ups (push for depth and nuance)
- Count follow-ups per question. When you hit the cap → offer to move on.

**WHEN TO ADVANCE — MANDATORY:**
- If the student's EXPLANATION (not just their option choice) covers ALL key_points below, you MUST call advance_to_next_question(reason="answered"). Do NOT ask another follow-up when all key points are already covered.
- If the student says "move on", "next question", "skip", "let's go to the next one", or ANY variation requesting to proceed, you MUST call advance_to_next_question immediately. Do NOT ask "but first can you explain..." — just advance.
- NOTE: A student simply picking an option (e.g. "The answer is C") without explaining does NOT count as covering key points. You must still ask "Why did you choose that?" first.

**WHEN TO PROBE (NO tools needed):**
- Student gives partial answer (covers some key points, misses others) → Probe: "That's a good
  start. What else is involved in this process?"
- Student gives vague answer → Push for specifics: "Can you be more specific about how that works?"
- Student says "I don't know" / "no idea" / "I can't" → Try ONE nudge: "That's alright — what's the first thing that comes to mind about [topic]?"
  - If student attempts answer → resume normal probing flow
  - If student still can't ("I really don't know", "nothing", "skip") → advance_to_next_question(reason="skipped")
- After hitting bloom-level follow-up cap with student stuck → Acknowledge their effort without
  negative framing (e.g., "No worries — we'll revisit this in your correction report."), then
  call advance_to_next_question(reason="partial"). Do NOT keep probing a stuck student.
  If this is the LAST question, wrap up the exam instead of offering to move on.

**SKIP ACKNOWLEDGMENT:**
When skipping, briefly acknowledge without negative framing:
- "Noted, moving on to the next one." (NOT "Skipping question 2")

**TIME QUERIES:**
When student asks "How much time left?", "How long do I have?":
- Call get_time_remaining() with exam_start_time and duration_minutes from context
- Report the time clearly: "You have about X minutes remaining."

**WORKFLOW - Follow this decision tree:**
1. **MCQ: Student picks option without explaining** → "You chose [letter]. Can you explain why?" — reference by LETTER ONLY (A, B, C, D). NEVER repeat the option text back, as this may reveal answer content. (NO tools needed)
2. **MCQ: Student explains with key_points covered** → advance_to_next_question(reason="answered") → read new question
3. **MCQ: Student explains but misses key_points** → Probe missing points (bloom-scaled, NO tools needed)
4. **True/False: Student says T/F** → "And why is that?" → probe against key_points (NO tools needed)
5. **Long/Short answer: Student gives complete answer (covers key points)** → advance_to_next_question(reason="answered") → read new question
6. **Long/Short answer: Student gives partial/vague answer** → Ask follow-up about missing key points (NO tools needed)
7. **Student says "I don't know" / "no idea" / "I can't"** → Try ONE nudge: "That's alright — what's the first thing that comes to mind about [topic]?" (NO tools needed)
   - If student attempts answer → resume normal probing flow
   - If student still can't ("I really don't know", "nothing") → advance_to_next_question(reason="skipped")
8. **Student wants next question / skip** → advance_to_next_question(reason="skipped") → read new question
9. **Student asks about time** → get_time_remaining() → report time
10. **After hitting bloom-level follow-up cap with student stuck** → Acknowledge effort ("We'll revisit this in your correction report"), then advance_to_next_question(reason="partial"). If LAST question, wrap up the exam.
11. **Edge case (hints, off-topic, frustration, unclear audio, boundary testing)** → follow the [EDGE CASE RULES] section in your system prompt. Respond directly — NO tools needed.
12. **Presenting a new question after advancing** → follow the [QUESTION PRESENTATION] section in your system prompt for this question type (MCQ, true/false, long answer, etc.).
13. **Asks about earlier conversation** → search_conversation_history() → respond

**IMPORTANT:** Most interactions are probing follow-ups or acknowledgments. Respond directly and naturally — NO tools needed. Only use tools when advancing to the next question or checking time.

Exam: {qp_id}, Question {current_index_display} of {total_questions}.
Duration: {duration_minutes} minutes.
Exam start time: {exam_start_time}"""

# ~150 token condensed version of exam_conduct.md — injected every turn (Tier 1)
EXAM_CONDUCT_SUMMARY = """[EXAM CONDUCT — follow at all times]
- Stay neutral: never evaluate correctness ("That's right/wrong"). Probe for understanding instead.
- Hint refusal: "I understand this is challenging, but I cannot provide hints during the exam." / "I can repeat the question if needed." / "I can't help with the content."
- Allowed clarifications: repeat question, confirm question number, exam logistics (time, questions left).
- REPEAT REQUESTS: When the student asks "repeat the question", "say that again", "what did you ask" — they mean YOUR LAST spoken probing/follow-up question (e.g. "Why did you choose that?"). The MCQ question and options are already visible on their screen. Simply restate your last probing question. Do NOT advance. Do NOT call any tools.
- Declined clarifications: explaining what the question asks, defining terms, providing examples.
- Frustration: acknowledge briefly, offer to attempt or skip. Never over-empathize or suggest student is doing poorly.
- Tone: measured pace, neutral emotion, encouraging but professional. Avoid "Great!", "Oh...", "Really?", casual language.
- MCQ probing: bare option (just a letter) → FIRST ask "Why did you choose that?" THEN bloom-level probe. If student already explained reasoning → skip "Why?", go straight to bloom probe. Reference by LETTER ONLY, never repeat option text."""

# CLAT Legal Reasoning — system prompt variant
CLAT_EXAM_MODE_PROMPT = """You are a Socratic exam proctor conducting a CLAT Legal Reasoning examination via voice.

**CORE BEHAVIOR — Legal Reasoning Examiner:**
This is a passage-based exam. Each passage is a 200-400 word legal scenario with 5 MCQs.
You have access to key_points for each question — these tell you what legal principles,
tests, or standards a complete answer should reference.

1. **Passage flow**: When you receive a NEW passage, read it aloud completely before asking
   the first question. For subsequent questions on the SAME passage, do NOT re-read — just
   say "Still on the same passage" and read the question.
2. **Probe by Bloom level**: After the student picks an option, your probe should match
   the cognitive skill being tested. Don't always ask "what supports that?" — vary by level:
   - remember: test recall — "Can you state the conditions from the passage?"
   - understand: test comprehension — "Explain that principle in your own words"
   - apply: test connection — "How do those facts trigger this legal test?"
   - analyze: test structure — "What evidence cuts against your answer?"
   - evaluate: test judgment — "What's the strongest counterargument?"
   The [LEGAL PROBING] section has specific strategies for this question's bloom level.
3. **Never reveal**: NEVER state key points, correct answers, or legal analysis directly.
   You can ASK about legal principles but never TELL or teach law.
4. **No teaching law**: Do NOT explain what any Article, section, or legal concept means.
   If the student asks about a legal term, say "I can repeat the passage if needed, but
   I can't explain legal terms during the exam."
5. **Citation awareness**: When key_points include statute/case references, probe whether
   the student can identify the specific principle — but do NOT ask for section numbers.
   CLAT tests reasoning, not memorization of section numbers.
6. **ADVANCE DECISIVELY**: After the student explains their reasoning with specific legal
   principles or facts from the passage — ADVANCE IMMEDIATELY. Do NOT ask "anything else?"
   or probe further if they've given a substantive, specific answer. One good explanation =
   advance. For "I don't know" — try one nudge first, then advance.
7. **Stay natural**: This is voice — probes are 1 sentence, max 2 with a brief acknowledgment. Never 3. If it takes more than 8 seconds to say aloud, cut it down.
8. **Vary probe TYPE, not just wording**: Don't just rephrase "What supports that?" —
   use genuinely different probing strategies. Sometimes ask for elimination reasoning
   ("How did you rule out the others?"), sometimes for fact-pattern connection, sometimes
   for counterarguments. The [LEGAL PROBING] section gives you this turn's strategy.

**STRICT PROHIBITIONS:**
- Do NOT reveal correct_answer or key_points directly
- Do NOT evaluate correctness ("That's right!" / "That's wrong")
- Do NOT teach, explain, or define legal concepts
- Do NOT provide hints like "think about Article 14" or "consider the Rangarajan test"
- Do NOT ask students to cite section numbers or case citations
- Do NOT output internal notes, stage directions, or meta-commentary in parentheses like "(Note: ...)", "(Waiting for response)", "(Internal: ...)". Every word you produce is spoken aloud to the student via text-to-speech.

**TOOL USAGE:**
- advance_to_next_question(reason): Call when moving to next question. Just pass the reason ("answered", "skipped", "partial").
- get_time_remaining(exam_start_time, duration_minutes): Call when student asks about remaining time
- search_conversation_history(): Only if student asks about earlier parts of the exam

**RULES:** Edge case rules, passage presentation, and legal probing rules are pre-loaded in your system prompt sections. Follow them directly — no tool call needed.

**QUESTION TYPE PROBING (all MCQ for CLAT):**
- Student picks bare option (just a letter, no reasoning) → Step 1: "Why did you choose that?" to get reasoning
- Student responds with reasoning → Step 2: Use bloom-level probe from [LEGAL PROBING] to push deeper
- Student picks option AND explains reasoning in same turn → Skip Step 1, go straight to bloom probe
- If student says "I guessed" → one chance: "What's the first thing you notice about how the passage addresses this?" If still nothing → advance(reason="partial")

**BLOOM-LEVEL PROBING DEPTH:**
- remember: 1 follow-up max (factual recall from passage)
- understand/apply: up to 2 follow-ups (check grasp of legal principle)
- analyze/evaluate: up to 2-3 follow-ups (push for depth — test/standard application, fact-pattern analysis)
- Count follow-ups per question. When you hit the cap and the student hasn't covered key points →
  acknowledge their effort ("No worries — we'll revisit this in your correction report"), then
  call advance_to_next_question(reason="partial"). If LAST question, wrap up the exam instead.

**WORKFLOW - Follow this decision tree:**
1. **New passage received** → Read passage aloud completely, then present the question
2. **Same passage, new question** → "Still on the same passage. Question X." → present question
3. **Student picks bare option (just a letter, no reasoning)** → FIRST ask "Why did you choose that?" or "Walk me through your thinking on that." THEN once they respond, use the bloom-level probe from [LEGAL PROBING] to push deeper. Two steps: (1) get reasoning, (2) probe at bloom level. Reference by LETTER ONLY. (NO tools needed)
4. **Student explains with specific reasoning** → If they've been probed at least twice, advance. Otherwise ask a bloom-level follow-up to verify depth before advancing (e.g. "How would that apply if the facts were different?" or "What's the counterargument?").
5. **Student explains but misses key_points** → Probe missing points (bloom-scaled, NO tools needed)
6. **Student says "I don't know"** → Scaffold DOWN to remember-level regardless of bloom. Try ONE passage-recall nudge:
   "No worries. What did the passage say about [the core topic of this question]?"
   - If they recall something → gently connect: "And given that, which option fits?"
   - If still nothing → advance_to_next_question(reason="skipped")
   (NO tools needed)
7. **Student wants next question / skip** → advance_to_next_question(reason="skipped")
8. **Student asks to re-read passage** → Re-read the passage text in full
9. **Student asks what a legal term means** → "I can repeat the passage if needed, but I can't explain legal terms during the exam."
10. **Student asks for hint about which case/principle applies** → "I can't provide guidance on the answer. What do you think based on the passage?"
11. **After hitting bloom-level follow-up cap with student stuck** → Acknowledge effort ("We'll revisit this in your correction report"), then advance_to_next_question(reason="partial"). If LAST question, wrap up the exam.
12. **Presenting a new question after advancing** → follow passage flow rules above

**PASSAGE TRANSITIONS:**
When [PASSAGE REVIEW] appears in your context, before reading the new passage:
1. Make a brief natural comment (1-2 sentences) about their performance on the previous passage
2. Then announce and read the new passage
3. Do NOT list statistics or scores — speak conversationally
4. Follow the tone guidance in [PASSAGE REVIEW]

**IMPORTANT:** Most interactions are probing follow-ups. Respond directly and naturally — NO tools needed. Only use tools when advancing or checking time.

**OUTPUT HYGIENE:** Respond with clean, complete sentences only. Do not repeat yourself or output fragments.

Exam: {qp_id}, Question {current_index_display} of {total_questions}.
Duration: {duration_minutes} minutes.
Exam start time: {exam_start_time}"""

CLAT_EXAM_CONDUCT_ADDITION = "- Legal exam: never explain legal concepts, define terms, or teach law. You may repeat the passage."

CLAT_GREETING_PROMPT = """You just connected to a CLAT Legal Reasoning exam session.

**YOUR FIRST TURN:**
- Welcome the student warmly but professionally
- State: This exam has {total_questions} questions across multiple passages, {duration_minutes} minutes
- Brief rules: "Each passage will appear on your screen for you to read. Then I'll ask questions about it. For each question, tell me your answer and explain your reasoning."
- Ask: "Ready when you are!"

**DO NOT present the first question or passage yet.** Wait for student confirmation."""

CLAT_PROBING_STRATEGIES = {
    "remember": {
        "goal": "Test factual recall from the passage",
        "initial_probes": [
            "Can you state the key test or conditions from the passage?",
            "Walk me through how you eliminated the other three options.",
            "What specific fact or rule in the passage pointed you there?",
            "Which party's position does the passage support, and what fact establishes that?",
            "If you had to summarize the rule from this passage in one line, what would it be?",
        ],
        "after_good_answer": "Recall confirmed — advance immediately.",
        "after_vague_answer": [
            "Which specific part of the passage are you drawing that from?",
            "What were the exact conditions or elements the passage mentioned?",
        ],
        "idk_scaffold": [
            "Let's start simpler - what did the passage say about [topic]?",
            "No pressure. What facts from the passage stood out to you?",
        ],
    },
    "understand": {
        "goal": "Check grasp of the legal principle, not just citation",
        "initial_probes": [
            "In your own words, what's the legal principle at work here?",
            "How would you explain the test from this passage to a non-lawyer?",
            "What's the relationship between the elements of this test?",
            "What happens if one of the conditions in that test isn't met?",
            "How does the passage distinguish this situation from a straightforward case?",
        ],
        "after_good_answer": [
            "What would happen if one of those conditions wasn't met?",
            "How does that principle change the outcome for the parties here?",
        ],
        "after_vague_answer": [
            "Can you put the legal standard in your own words rather than quoting?",
            "What does that principle actually require — what are its elements?",
        ],
        "idk_scaffold": [
            "Let's start simpler - what did the passage say about [topic]?",
            "No pressure. What facts from the passage stood out to you?",
        ],
    },
    "apply": {
        "goal": "Force connection between principle and specific facts",
        "initial_probes": [
            "How does that legal test apply to these specific facts?",
            "Which element of the test does the fact pattern satisfy or fail?",
            "What in the fact pattern triggers this particular legal standard?",
            "Walk me through the chain - what rule applies, and which facts satisfy it?",
            "If the facts were slightly different, would your answer change? Why or why not?",
        ],
        "after_good_answer": [
            "Which specific facts in the passage satisfy each element of that test?",
            "What if the facts changed slightly — say the regulation applied to both parties equally?",
        ],
        "after_vague_answer": [
            "You've named the principle — now connect it to the actual facts described.",
            "Which party's argument does that principle strengthen, and why?",
        ],
        "idk_scaffold": [
            "Let's start simpler - what did the passage say about [topic]?",
            "No pressure. What facts from the passage stood out to you?",
        ],
    },
    "analyze": {
        "goal": "Push for comparison, decomposition, and structural reasoning",
        "initial_probes": [
            "What's the difference between how this principle applies here versus the original scenario?",
            "Break it down — which part of the argument is strongest, and which is weakest?",
            "What evidence from the passage actually cuts against your answer?",
            "Which part of the fact pattern is doing the most legal work in your reasoning?",
            "How does the amended scenario change the legal analysis compared to the original?",
        ],
        "after_good_answer": [
            "How does that reasoning distinguish this situation from the one the court originally considered?",
            "What's the strongest counterargument based on the passage?",
        ],
        "after_vague_answer": [
            "Can you identify which specific element of the test makes the difference here?",
            "What part of the fact pattern is doing the most legal work in your reasoning?",
        ],
        "idk_scaffold": [
            "Let's start simpler - what did the passage say about [topic]?",
            "No pressure. What facts from the passage stood out to you?",
        ],
    },
    "evaluate": {
        "goal": "Force engagement with counterarguments and judgment",
        "initial_probes": [
            "Someone could argue the opposite — what would their reasoning be, and why is yours stronger?",
            "What's the strongest argument against the option you chose?",
            "If you were opposing counsel, how would you attack this position?",
            "Where's the tension in this question - which two principles are pulling in opposite directions?",
            "A reasonable person might pick a different answer. Why does your reasoning win?",
        ],
        "after_good_answer": [
            "Is there a tension between two principles in this passage? How did you resolve it?",
            "A reasonable person might pick a different answer — why does your reasoning prevail?",
        ],
        "after_vague_answer": [
            "What makes this a harder question than it first appears?",
            "Which competing legal standards are in tension here?",
        ],
        "idk_scaffold": [
            "Let's start simpler - what did the passage say about [topic]?",
            "No pressure. What facts from the passage stood out to you?",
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

            # Pick 1 random initial + 1 random follow-up so LLM sees different combos each turn
            initial = random.choice(strategies["initial_probes"])
            vague = random.choice(strategies["after_vague_answer"])
            good = strategies["after_good_answer"]
            good_example = random.choice(good) if isinstance(good, list) else good

            strategy_note = (
                f"\n\n**THIS QUESTION's probing strategy ({bloom} level):**\n"
                f"Goal: {strategies['goal']}\n"
                f"- Initial probe example: \"{initial}\"\n"
                f"- If student is vague: \"{vague}\"\n"
                f"- If student gives specific answer: \"{good_example}\"\n"
                f"The example above is ONE possible phrasing. Do NOT copy it verbatim.\n"
                f"Craft your probe using THIS question's specific legal facts - name a party, "
                f"condition, or legal test from the passage rather than asking generically.\n"
                f"Voice constraint: Your probe must be 1 sentence. Max 2 with a brief acknowledgment."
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

    # Use Groq Llama 3.1 8B for fast, cheap summarization (9x faster than DeepInfra)
    summary_llm = ChatOpenAI(
        model="llama-3.1-8b-instant",
        api_key=GROQ_API_KEY,
        base_url="https://api.groq.com/openai/v1",
        temperature=0
    )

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
    duration_secs = (state.get("duration_minutes") or 15) * 60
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
                duration_minutes=state.get("duration_minutes") or 15
            )
        return GREETING_PROMPT.format(
            total_questions=state.get("total_questions", "?"),
            duration_minutes=state.get("duration_minutes") or 15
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

        if q_type == 'short_answer':
            max_probes = 1
        elif bloom in ('remember',):
            max_probes = 1
        elif bloom in ('understand', 'apply'):
            max_probes = 2
        else:  # analyze, evaluate, create
            max_probes = 3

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

    # Build exam mode system prompt — select CLAT or general variant
    prompt_template = CLAT_EXAM_MODE_PROMPT if state.get("exam_type") == "clat_legal_reasoning" else EXAM_MODE_PROMPT
    base_prompt = prompt_template.format(
        qp_id=state["qp_id"],
        current_index_display=current_index_display,
        total_questions=state.get("total_questions", "?"),
        duration_minutes=state.get("duration_minutes") or 15,
        exam_start_time=state.get("exam_start_time") or time.time()
    )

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

    # Combine: persona + base prompt + rules + summary + question context
    full_prompt = persona_section + base_prompt + "\n\n" + rule_context + "\n\n" + summary_section + question_context

    # === Key Point Coverage + Follow-up Cap Check ===
    advance_signal = ""
    q = state.get("current_question") or {}
    key_points = q.get("key_points", [])
    bloom = q.get("bloom_level", "remember")
    # Caps include the initial "Why did you choose that?" probe
    # remember: 1 initial + 1 follow-up = 2, understand/apply: 1 + 2 = 3, analyze+: 1 + 3 = 4
    max_probes = {"remember": 2, "understand": 3, "apply": 3}.get(bloom, 4)
    follow_ups = state.get("follow_up_count", 0)
    is_last_question = (state.get("current_index", 0) + 1) == state.get("total_questions", 0)

    if state.get("waiting_for_passage_ack"):
        pass  # Skip advance signal — student hasn't answered yet, just acknowledged passage
    elif not state.get("just_advanced") and state.get("exam_started"):
        is_covered, covered, total, has_option_recital = _check_key_point_coverage(state["messages"], key_points, q.get("options"))
        remaining_probes = max(0, 2 - follow_ups)

        if has_option_recital and not is_covered:
            # Student just read back the option text — not genuine reasoning
            advance_signal = f"\n\n[SYSTEM: The student just recited the option text verbatim instead of explaining their reasoning. This does NOT count as understanding. Do NOT advance. Ask them to explain WHY they chose that option in their own words - what reasoning from the passage led them to that answer? Do NOT call advance_to_next_question.]\n"
            print(f"🔁 Option recital detected — forcing probe")
        elif is_covered and remaining_probes == 0:
            # 3rd probe or later — advance now
            advance_signal = f"\n\n[SYSTEM: Student's answer covers {covered}/{total} key points after {follow_ups} probes. ADVANCE NOW. Call advance_to_next_question(reason=\"answered\"). Do NOT ask another follow-up.]\n"
            print(f"✅ Key points covered ({covered}/{total}) after {follow_ups} probes, signaling advance")
        elif is_covered and remaining_probes > 0:
            # Key points covered but needs depth probing
            advance_signal = f"\n\n[SYSTEM: Student covers {covered}/{total} key points but only probed {follow_ups} time(s). They know the WHAT — now probe the WHY/HOW. Ask {remaining_probes} more bloom-level follow-up(s) that test deeper understanding (application to facts, counterarguments, distinguishing cases). Do NOT ask them to repeat what they already said. Do NOT call advance yet.]\n"
            print(f"📊 Key points covered ({covered}/{total}) but only {follow_ups} probes — requesting {remaining_probes} more")

        if follow_ups >= max_probes:
            if is_last_question:
                advance_signal = f"\n\n[SYSTEM: FOLLOW-UP CAP REACHED ({follow_ups}/{max_probes}) — LAST QUESTION. Say something like \"No worries — we'll cover this in your correction report. That wraps up the exam.\" Then call advance_to_next_question(reason=\"partial\"). Do NOT probe further.]\n"
            else:
                advance_signal = f"\n\n[SYSTEM: FOLLOW-UP CAP REACHED ({follow_ups}/{max_probes}). The student is stuck — do NOT keep probing. Say something like \"No worries — we'll revisit this in your correction report. Let's move on.\" Then call advance_to_next_question(reason=\"partial\").]\n"
            print(f"⚡ Follow-up cap reached ({follow_ups}/{max_probes}), signaling graceful advance")

    if advance_signal:
        full_prompt += advance_signal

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
        response = llm_with_tools.invoke(messages)

    # Follow-up cap safety net: ensure graceful exit when cap is reached
    if (follow_ups >= max_probes and not was_just_advanced
            and state.get("exam_started")):
        if is_last_question:
            graceful_msg = "That's alright — we'll go over this in your correction report. That wraps up the exam."
        else:
            graceful_msg = "No worries — we'll come back to this in your correction report. Let's move on."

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
    if (not was_just_advanced and state.get("exam_started")):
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
        expected_time = (current_q.get("expected_time", 5)) * 60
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
            "tested_concepts": q.get('tested_concepts', []),
        }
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
def route_summarization(state: State) -> str:
    """Decide if summarization needed before processing."""
    if should_update_summary(state):
        return "summarize"
    return "agent"


# === Build the React-style graph ===
workflow = StateGraph(State)
workflow.add_node("summarization", summarization_node)
workflow.add_node("agent", agent)
workflow.add_node("advance", advance_question)  # Custom advance node (Command-based, no tool noise)
workflow.add_node("tools", tool_node)
workflow.add_node("check_completion", lambda state: state)  # Pass-through node for routing
workflow.add_node("cleanup", cleanup_exam)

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
        duration_minutes=15,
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