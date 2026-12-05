"""
Correction Agent: deep exam analysis on Kimi-K2.6 (DeepInfra), see CORRECTION_MODEL.

This agent:
1. Receives exam conversation + question paper
2. Analyzes each answer against correct_answer and key_points
3. Calculates Bloom's taxonomy and difficulty breakdowns
4. Generates detailed feedback and recommendations
"""
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field, ValidationError
from typing import Optional
from datetime import datetime
import json
import os
from dotenv import load_dotenv

load_dotenv()

# gpt-6.2-sol on OpenAI, reasoning effort "low" (docs/decisions/0036): 48-65 s per 10-question report and
# about $0.07, against 94-477 s for Kimi-K2.6 on DeepInfra, and it applies the "after a cue counts half" rule
# that Kimi ignored. CORRECTION_MODEL overrides the model: an id starting "gpt-" goes to OpenAI, anything else
# to DeepInfra (e.g. "moonshotai/Kimi-K2.6", which reasons for thousands of tokens, hence the output caps).
CORRECTION_MODEL = os.getenv("CORRECTION_MODEL", "gpt-6.2-sol")
CORRECTION_MAX_TOKENS = 16000
CORRECTION_MAX_TOKENS_CLAT = 24000
# OpenAI models (ids starting "gpt-") go to the OpenAI API; anything else is a DeepInfra id. gpt-6 models are
# reasoning models: they take reasoning_effort (CORRECTION_REASONING_EFFORT, default "low") and no temperature.
_IS_OPENAI = CORRECTION_MODEL.startswith("gpt-")
CORRECTION_REASONING_EFFORT = os.getenv("CORRECTION_REASONING_EFFORT", "low")
if _IS_OPENAI:
    _reasoning = CORRECTION_MODEL.startswith("gpt-6")
    llm = ChatOpenAI(
        model=CORRECTION_MODEL,
        api_key=os.getenv("OPENAI_API_KEY"),
        max_tokens=CORRECTION_MAX_TOKENS,
        **({"model_kwargs": {"reasoning_effort": CORRECTION_REASONING_EFFORT}} if _reasoning else {"temperature": 0.3}),
    )
else:
    llm = ChatOpenAI(
        model=CORRECTION_MODEL,
        base_url="https://api.deepinfra.com/v1/openai",
        api_key=os.getenv("DEEPINFRA_API_KEY"),
        temperature=0.3,
        max_tokens=CORRECTION_MAX_TOKENS,
    )


class CorrectionGenerationError(Exception):
    """The LLM response could not be turned into a report. Raised instead of
    returning a placeholder report, so the Celery task retries and, if it
    keeps failing, marks the session FAILED rather than saving a fake 0%."""


# ============ Schemas ============

class BloomBreakdown(BaseModel):
    remember: Optional[float] = Field(default=None, description="Score % for remember-level questions (None = not tested)")
    understand: Optional[float] = Field(default=None, description="Score % for understand-level questions (None = not tested)")
    apply: Optional[float] = Field(default=None, description="Score % for apply-level questions (None = not tested)")
    analyze: Optional[float] = Field(default=None, description="Score % for analyze-level questions (None = not tested)")
    evaluate: Optional[float] = Field(default=None, description="Score % for evaluate-level questions (None = not tested)")
    create: Optional[float] = Field(default=None, description="Score % for create-level questions (None = not tested)")


class QuestionResult(BaseModel):
    question_index: int = Field(description="0-based position in the questions list (Question 1 is 0)")
    question_text: str
    section: Optional[str] = None  # CLAT mock section (english, legal_reasoning, ...); set server-side
    bloom_level: str
    difficulty: str
    user_answer_summary: str
    is_correct: Optional[bool] = None  # None if partial
    score: float = Field(ge=0.0, le=1.0)
    feedback: str
    key_points_covered: list[str] = []
    key_points_missed: list[str] = []
    improvement_tips: str = ""


class PassageBreakdown(BaseModel):
    """CLAT-specific: per-passage comprehension analysis."""
    passage_id: str
    passage_topic: str                  # e.g., "Constitutional Law — Fundamental Rights"
    comprehension_score: float          # 0-100
    questions_in_passage: int
    questions_correct: int
    legal_principles_tested: list[str]
    principles_demonstrated: list[str]
    principles_missed: list[str]
    feedback: str


class ConceptResult(BaseModel):
    """CLAT-specific: per-concept mastery analysis."""
    concept: str                        # e.g., "Reasonable Classification Test"
    questions_tested: int
    avg_score: float                    # 0-1
    demonstrated: bool                  # Did student show understanding?
    feedback: str


class CorrectionReport(BaseModel):
    exam_id: str
    user_id: str

    # Scores
    total_score: float = Field(ge=0.0, le=100.0)
    questions_attempted: int
    questions_correct: int

    # Bloom's Taxonomy Breakdown
    bloom_breakdown: BloomBreakdown

    # Difficulty Breakdown (None = not tested at this level)
    basic_score: Optional[float] = None
    intermediate_score: Optional[float] = None
    advanced_score: Optional[float] = None

    # Analysis
    strengths: list[str] = []
    weaknesses: list[str] = []
    overall_feedback: str
    study_recommendations: list[str] = []

    # Per-question breakdown
    question_results: list[QuestionResult] = []

    # CLAT-specific (optional, only populated for CLAT exams)
    passage_breakdowns: list[PassageBreakdown] = []
    concept_results: list[ConceptResult] = []

    # CLAT marking scheme (+1 correct, -0.25 wrong, 0 skipped). Only set for
    # CLAT text mocks, where correctness is computed server-side.
    marks_obtained: Optional[float] = None
    max_marks: Optional[float] = None
    questions_wrong: Optional[int] = None

    # Meta
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    model_used: str = CORRECTION_MODEL.split("/")[-1]


class TextAttempt(BaseModel):
    """Per-question payload for text-mode exams.

    Replaces the synthesized voice transcript. The runner ships these
    structured records directly; correctness and aggregate scores are
    computed deterministically server-side, and the LLM only contributes
    qualitative feedback.

    Behavioural-signal fields (answer_changes, time_secs_first_look,
    revisits, eliminated_options, confidence, scratch_notes) are
    Optional so issue 2's runner can populate them as they're added
    without bumping the wire format. Today only the basics
    (selected_option, time_secs_total, flagged_at_submit) are filled
    from `/clat/mock/[sessionId]`.
    """
    question_id: str
    question_index: int                       # 0-based, matches questions[] order
    selected_option: Optional[str] = None     # "A".."D" for MCQ, None if skipped
    free_text: Optional[str] = None           # for non-MCQ (long answer)
    is_correct: Optional[bool] = None         # server-computed for MCQ; None for non-MCQ / skipped
    score: float = 0.0                        # server-computed: 1.0 correct / 0.0 wrong / 0.0 skipped

    time_secs_total: int = 0
    time_secs_first_look: Optional[int] = None
    answer_changes: list[dict] = []           # [{"from": "A", "to": "B", "at_secs": 45}, ...]
    revisits: int = 0
    flagged_at_submit: bool = False
    eliminated_options: list[str] = []        # ["A", "D"] if UI exposes strike-through
    confidence: Optional[int] = None          # 1-5 if UI asks
    scratch_notes: Optional[str] = None


class CorrectionInput(BaseModel):
    exam_id: str
    qp_id: str
    user_id: str
    thread_id: str
    mode: str = "exam"
    exam_type: str = "general"  # "general", "clat_legal_reasoning" (voice) or "clat_mock" (text)
    interface: str = "voice"   # "voice" or "text" — drives prompt selection + grading path
    questions: list[dict]  # From QP in Redis
    messages: list[dict] = []   # From conversation — voice path only
    text_attempts: Optional[list[TextAttempt]] = None  # text path only
    total_questions: int
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    time_per_question: Optional[dict] = None  # {index: {actual_secs, expected_secs, status, ...}}
    student_persona: Optional[dict] = None  # Snapshot from exam start checkpoint


# ============ Prompts ============

CORRECTION_PROMPT = """You are an expert exam evaluator and educational analyst.

## STUDENT PROFILE (at exam start)
{student_profile}

IMPORTANT: Use this profile ONLY for contextual feedback — do NOT let it influence scoring.
Grade strictly against key_points and correct_answer. Then use the profile to add insight:
- For weak areas: note if answers confirm the weakness or show improvement
- For prerequisite gaps: note if answers reveal missing foundation knowledge
- For strong areas: note if performance matches expected strength or unexpectedly drops
- Reference specific concept names in feedback when relevant

## EXAM QUESTIONS
Each question has metadata including bloom_level (remember/understand/apply/analyze/evaluate/create), difficulty (basic/intermediate/advanced), correct_answer, and key_points.

```json
{questions_json}
```

## TIME PER QUESTION
{time_data}

## EXAM CONVERSATION
This is the full conversation between the exam agent and student. Extract the student's answers for each question.

```
{conversation}
```

## YOUR TASK

1. **For each question:**
   - Identify the student's answer(s) from the conversation
   - Compare against correct_answer and key_points
   - Score from 0.0 to 1.0 (blended: correctness + reasoning quality). A correct answer with no explanation caps at 0.5. Full marks require demonstrated understanding through key_points coverage.
   - List which key_points were covered vs missed
   - Prompted points: a key point the student gave only after the examiner named its topic (a cue such as "What about the internal resistance?") counts half. List it in key_points_covered with " (after a cue)" at the end. A point the examiner stated itself does not count for the student. Points the student raised unprompted count in full.
   - Provide constructive feedback

2. **Calculate Bloom's Taxonomy Breakdown:**
   - Group questions by bloom_level
   - Calculate average score for each level
   - Return as percentages (0-100)

3. **Calculate Difficulty Breakdown:**
   - Group questions by difficulty (basic/intermediate/advanced)
   - Calculate average score for each level

4. **Provide Overall Analysis:**
   - 3-5 specific strengths (what they did well)
   - 3-5 specific weaknesses (areas needing improvement)
   - Overall feedback paragraph
   - 3-5 study recommendations

## OUTPUT FORMAT
Return ONLY valid JSON matching this schema (no markdown code blocks):
{output_schema}
"""


CLAT_CORRECTION_PROMPT = """You are an expert CLAT (Common Law Admission Test) evaluator specializing in legal reasoning assessment.

## STUDENT PROFILE (at exam start)
{student_profile}

IMPORTANT: Use this profile ONLY for contextual feedback — do NOT let it influence scoring.
Grade strictly against key_points, correct_answer, and legal reasoning quality.

## EXAM FORMAT
This is a CLAT Legal Reasoning exam. Questions are grouped by PASSAGE — each passage presents a legal scenario, and 4-5 questions test the student's understanding of that passage. The student answers via voice (spoken responses), so evaluate the substance of their reasoning, not the formality of their language.

Each question includes:
- `passage_id`, `passage_text`, `passage_chapter`, `passage_section` — the legal passage context
- `tested_concepts` — specific legal principles being tested (e.g., "Reasonable Classification Test", "Right to Equality")
- `options` — MCQ choices (A, B, C, D)
- `correct_answer` — the correct option
- `key_points` — reasoning points that justify the correct answer
- `bloom_level` — cognitive level (remember/understand/apply/analyze/evaluate)

```json
{questions_json}
```

## TIME PER QUESTION
{time_data}

## EXAM CONVERSATION
This is the full voice conversation between the AI proctor and student. The student's answers may span multiple turns (initial answer, follow-up probing, self-correction). Track the FULL arc of each answer — the student may start wrong and arrive at the correct reasoning through dialogue.

```
{conversation}
```

## YOUR TASK

### 1. Per-Question Analysis
For each question:
- **Identify the student's final answer** from the conversation (they may revise across turns)
- **Score the answer** (0.0 to 1.0, blended -- option selection + reasoning quality):
  - **Option selection (up to 0.5)**: 0.5 if correct option clearly selected, 0.0 if wrong option, 0.25 if option was garbled/unclear but likely correct from context
  - **Reasoning quality (up to 0.5)**: Based on key_points coverage:
    - 0.5 = most key_points demonstrated with clear legal reasoning
    - 0.25 = some key_points covered or partial reasoning
    - 0.0 = no reasoning given (bare option pick, said "Next" immediately, or skipped probing)
  - Examples: Correct option + strong reasoning = 1.0. Correct option + zero reasoning = 0.5. Wrong option + good reasoning = 0.25. No clear answer = 0.0.
  - RULE: If key_points_covered is empty, reasoning score MUST be 0.0. A bare letter pick with no explanation caps at 0.5.
  - RULE: If the agent said "No worries -- we'll come back to this in your correction report" it means the student was stuck or gave insufficient reasoning. Score reasoning accordingly (likely 0.0-0.25).
- **Detecting non-answers**: Student answers via voice (STT transcription). Watch for:
  - Garbled STT: "Option eight", "Police protection" -- NOT valid A/B/C/D selections. These are speech-to-text errors, not student mistakes. If the intended option is inferable from context (e.g., "Option eight" likely means "Option A", the agent probed about a specific option), credit the inferred option at full value (0.5). Only mark as unclear (0.25) if you genuinely cannot determine which option the student intended.
  - Filler words: "Mhmm", "Yeah", "Hello?" -- NOT answers, ignore these.
  - Bare option + immediate skip: "option b" then "Next" -- credit option (0.5) but reasoning = 0.0.
  - Student changed answer mid-question: Use the LAST clearly stated option as their final answer.
- **Evaluate legal reasoning quality** (beyond just picking the right letter):
  - Did they cite the correct legal principle/test/case?
  - Did they correctly apply the principle to the passage facts?
  - Did they distinguish between similar concepts?
  - Quality of legal analysis (articulation, not just "right answer")
- **Note probing behavior**: If the agent probed and the student improved their answer, credit the final option and reasoning, with one limit: a reasoning point the student reached only after the agent named its topic or pointed them to the fact counts half (list it in key_points_covered with " (after a cue)" at the end), and a point the agent stated itself does not count. "Most key_points demonstrated" (0.5) needs most of them without a cue
- **key_points_covered**: Which key reasoning points did they demonstrate?
- **key_points_missed**: Which key reasoning points were absent?
- **feedback**: Specific, constructive — reference the legal principle by name
- **improvement_tips**: What the student should study to strengthen this area

### 2. Passage-Level Breakdown (CRITICAL for CLAT)
For EACH passage (group questions by `passage_id`):
- **comprehension_score** (0-100): How well did the student understand the passage's legal scenario?
- **legal_principles_tested**: All concepts tested across the passage's questions
- **principles_demonstrated**: Concepts the student showed understanding of
- **principles_missed**: Concepts the student failed to grasp or apply
- **feedback**: Passage-level assessment — did they understand the core legal issue?

### 3. Concept-Level Analysis
For EACH unique concept from `tested_concepts` across all questions:
- **questions_tested**: How many questions tested this concept?
- **avg_score**: Average score across questions testing this concept (0-1)
- **demonstrated**: Did the student show genuine understanding (not just lucky MCQ picks)?
- **feedback**: What specifically to study about this concept

### 4. Bloom's Taxonomy Breakdown
Group questions by bloom_level, calculate average score per level (0-100).

### 5. Difficulty Breakdown
Group by difficulty (basic/intermediate/advanced), calculate average scores.

### 6. Overall Analysis
- **strengths** (3-5): Specific legal reasoning strengths — reference principles/concepts by name
- **weaknesses** (3-5): Specific gaps — reference the legal concepts and passage contexts
- **overall_feedback**: 2-3 paragraph assessment of the student's legal reasoning ability, referencing specific passages and concepts
- **study_recommendations** (3-5): CLAT-specific recommendations:
  - Reference specific legal principles/cases to review
  - Suggest passage types to practice with (e.g., "Constitutional Law passages involving Article 14 classification tests")
  - Reference Bloom's levels where the student struggled
  - Suggest study strategies (e.g., "Practice distinguishing between Anwar Ali Sarkar two-fold test and Royappa anti-arbitrariness principle")

## OUTPUT FORMAT
Return ONLY valid JSON matching this schema (no markdown code blocks):
{output_schema}
"""


# ──────────────────────────────────────────────────────────────────────
# Text-mode prompts (no transcript; structured TextAttempts)
# ──────────────────────────────────────────────────────────────────────

TEXT_CORRECTION_PROMPT = """You are an expert exam evaluator producing qualitative feedback for a TEXT MCQ exam.

The student took the exam in text mode, not voice. For each MCQ we ALREADY
KNOW whether the student got it right or wrong (server-computed from
their selected option vs the correct answer). DO NOT regrade. Your job
is qualitative: explain, cluster, and recommend.

## STUDENT PROFILE (at exam start)
{student_profile}

## EXAM QUESTIONS (with correct answers + key_points)
Passages (if any) appear once under `passages`, keyed by `passage_id`.
`question_index` is 0-based and is the index to use in `question_results`.
```json
{questions_json}
```

## STUDENT ATTEMPTS (one record per question)
Each record carries: selected_option, is_correct, time_secs_total,
flagged_at_submit, and (when present) behavioural signals
(answer_changes, revisits, first_look time, eliminated_options,
confidence).
```json
{attempts_json}
```

## YOUR TASK

For EACH question, produce a `QuestionResult` with:
- `is_correct`: copy from the attempt record (DO NOT change it).
- `score`: copy from the attempt record (DO NOT change it).
- `feedback`: 1-3 sentences. If correct, briefly affirm the concept and (when timing/flag/revisit signals suggest uncertainty) note that the student got it under doubt. If wrong, explain *why* the chosen option is wrong AND why the correct one is right. Reference the specific concept tested.
- `improvement_tips`: 1-2 sentences. What should the student review to lock in this concept?
- `key_points_covered` / `key_points_missed`: derive from whether the selected option was correct. Wrong → all key_points missed. Correct → all covered.
- `user_answer_summary`: short string like "Picked B" or "Skipped" or "Picked C, then changed to A".

Then provide:

- `strengths` (3-5): patterns of correctness — concept clusters where the student is strong.
- `weaknesses` (3-5): patterns of error — concept clusters or behavioural patterns (e.g., "rushed on intermediate Qs", "second-guessed correct picks").
- `overall_feedback`: 2 paragraphs, candid and specific. Reference behavioural signals when they reveal more than the raw score (e.g., flagged-and-correct shows recovered confidence; unflagged-and-wrong is a dangerous blind spot).
- `study_recommendations` (3-5): concrete next-step actions tied to the weak concepts.

DO NOT compute total_score, bloom_breakdown, difficulty scores, or
questions_correct — those are computed deterministically server-side.
Leave them as 0 / empty and the post-processor will fill them in.

## OUTPUT FORMAT
Return ONLY valid JSON matching this schema (no markdown code blocks):
{output_schema}
"""


CLAT_TEXT_CORRECTION_PROMPT = """You are an expert CLAT (Common Law Admission Test) evaluator producing qualitative feedback for a TEXT MOCK paper.

The student took the mock in text mode (not voice). MCQ correctness is
ALREADY COMPUTED from their selected_option vs each question's
correct_answer. DO NOT regrade. Your job is qualitative: explain
mistakes, cluster errors by concept, and write CLAT-specific
recommendations.

## STUDENT PROFILE (at exam start)
{student_profile}

## EXAM FORMAT
A full or partial CLAT UG mock paper — multiple sections (English,
Current Affairs/GK, Legal Reasoning, Logical Reasoning, Quantitative),
each made of PASSAGES with 4-6 questions per passage. Questions test
inference, application, and recall against the passage and against
external CLAT-syllabus knowledge.

Each question's metadata includes `section`, `passage_id`,
`passage_chapter`, `passage_section`, `tested_concepts`, `bloom_level`,
`difficulty`, and `correct_answer`.

## EXAM QUESTIONS
`passages` holds each passage once, keyed by `passage_id`; each entry in
`questions` points at its passage by `passage_id`. `question_index` is
0-based and is the index to use in `question_results`.
```json
{questions_json}
```

## STUDENT ATTEMPTS
Each record has selected_option, is_correct, score, time_secs_total,
flagged_at_submit, and any optional behavioural fields the runner
captured (answer_changes, revisits, eliminations, confidence).
```json
{attempts_json}
```

## YOUR TASK

### 1. Per-Question Feedback
For each `QuestionResult`:
- `is_correct`, `score`: COPY from the attempt — do not change.
- `user_answer_summary`: e.g. "Picked C" / "Skipped" / "Picked B, changed to D".
- `feedback`: 2-3 sentences. If correct, name the legal principle / concept and (if timing/flag suggests doubt) note the recovered confidence. If wrong, name the specific misconception the chosen option represents, then state why the correct option is right. Be concrete — name the case, statute, or rule.
- `improvement_tips`: 1-2 sentences naming what to study.
- `key_points_covered`/`key_points_missed`: covered if correct, missed if wrong.

### 2. Passage-Level Breakdown (CRITICAL for CLAT)
For EACH passage (group by `passage_id`):
- `comprehension_score` (0-100): pct of the passage's questions answered correctly.
- `legal_principles_tested`: union of `tested_concepts` across the passage's questions.
- `principles_demonstrated`: concepts tested by Qs the student got right.
- `principles_missed`: concepts tested by Qs the student got wrong.
- `feedback`: 1-2 sentences on whether the student grasped the passage's core idea, with behavioural context if signals warrant it (e.g., "answered the easy lookup but missed the inferential Q — likely a comprehension-depth issue, not a knowledge gap").

### 3. Concept-Level Analysis
For EACH unique concept in `tested_concepts`:
- `questions_tested`: count.
- `avg_score`: mean score across the Qs testing it.
- `demonstrated`: true if avg_score ≥ 0.5.
- `feedback`: what specifically to study about this concept.

### 4. Overall Analysis
- `strengths` (3-5): error patterns where the student is strong — reference principles by name. If signals show "confident-and-right", say so.
- `weaknesses` (3-5): error patterns to fix — reference specific concepts and (when relevant) behavioural pathologies ("confident-but-wrong", "second-guessed correct picks", "flagged honestly but couldn't recover").
- `overall_feedback`: 2-3 paragraphs. Reference specific passages and concepts. Be candid — CLAT students need diagnostic honesty, not generic encouragement.
- `study_recommendations` (3-5): CLAT-specific — name principles/cases to review, passage types to practice, Bloom levels to drill, and behavioural advice if calibration is off.

DO NOT compute `total_score`, `questions_correct`, `bloom_breakdown`,
or difficulty scores — those are server-computed. Set them to 0 /
empty; the post-processor fills them in.

## OUTPUT FORMAT
Return ONLY valid JSON matching this schema (no markdown code blocks):
{output_schema}
"""


# CLAT UG marking scheme.
CLAT_MARKS_CORRECT = 1.0
CLAT_MARKS_WRONG = -0.25

# User-doc questions are labelled basic/intermediate/advanced; the curated
# CLAT pool uses foundation instead of basic. Both map to `basic_score`.
_DIFFICULTY_BUCKETS = {
    "basic": "basic_score",
    "foundation": "basic_score",
    "intermediate": "intermediate_score",
    "advanced": "advanced_score",
}


def _difficulty_scores(pairs: list[tuple[str, float]]) -> dict[str, Optional[float]]:
    """Average (difficulty, score in 0-1) pairs into the report's three
    difficulty fields, as percentages. Untested buckets are None so the UI
    shows "Not tested" rather than 0%."""
    buckets: dict[str, list[float]] = {}
    for label, score in pairs:
        field = _DIFFICULTY_BUCKETS.get((label or "").strip().lower())
        if field:
            buckets.setdefault(field, []).append(score)
    return {
        field: (round(sum(buckets[field]) / len(buckets[field]) * 100, 1) if field in buckets else None)
        for field in ("basic_score", "intermediate_score", "advanced_score")
    }


def _index_offset(indexes: list, n_questions: int) -> int:
    """Return 1 if LLM-written `question_index` values look 1-based, else 0.

    The LLM numbers questions the way they were read out ("Question 1"), so
    it often returns 1-based indexes even though the schema says 0-based.
    The results page renders `question_index + 1` and mastery matches on the
    index, so an unshifted report shows Q2..Q11 and credits the wrong
    concepts (beta #19). If no index is 0 and every index fits 1..n, treat
    the set as 1-based.
    """
    ints = [i for i in indexes if isinstance(i, int)]
    if ints and 0 not in ints and all(1 <= i <= n_questions for i in ints):
        return 1
    return 0


def _normalize_question_indexes(results: list["QuestionResult"], n_questions: int) -> None:
    """Make voice-report `question_index` 0-based, in place."""
    offset = _index_offset([r.question_index for r in results], n_questions)
    for r in results:
        r.question_index -= offset


def format_conversation(messages: list[dict]) -> str:
    """Format messages for the prompt."""
    lines = []
    for msg in messages:
        role = msg.get("type", msg.get("role", "unknown"))
        content = msg.get("content", "")
        
        if role in ["human", "user"]:
            lines.append(f"STUDENT: {content}")
        elif role in ["ai", "assistant"]:
            lines.append(f"AGENT: {content}")
        elif role == "system":
            continue  # Skip system messages
        else:
            lines.append(f"{role.upper()}: {content}")
    
    return "\n".join(lines)


def _format_student_profile(persona: Optional[dict]) -> str:
    """Format student persona snapshot into structured context for the LLM."""
    if not persona:
        return "First exam — no prior mastery data available."

    lines = []

    overall = persona.get("overall_mastery")
    if overall is not None:
        lines.append(f"Overall mastery: {overall:.0%}")

    weak = persona.get("weak_concepts", [])
    if weak:
        lines.append("\nWeak concepts (decay-adjusted):")
        for c in weak:
            name = c.get("name", c) if isinstance(c, dict) else c
            score = c.get("effective_score") if isinstance(c, dict) else None
            trend = c.get("trend") if isinstance(c, dict) else None
            parts = [f"  - {name}"]
            if score is not None:
                parts.append(f"({score:.0%})")
            if trend:
                parts.append(f"[{trend}]")
            lines.append(" ".join(parts))

    strong = persona.get("strong_concepts", [])
    if strong:
        lines.append("\nStrong concepts:")
        for c in strong:
            name = c.get("name", c) if isinstance(c, dict) else c
            score = c.get("effective_score") if isinstance(c, dict) else None
            parts = [f"  - {name}"]
            if score is not None:
                parts.append(f"({score:.0%})")
            lines.append(" ".join(parts))

    gaps = persona.get("prerequisite_gaps", [])
    if gaps:
        lines.append("\nPrerequisite gaps:")
        for g in gaps:
            if isinstance(g, dict):
                lines.append(f"  - Missing: {g.get('missing', '?')} (needed for: {g.get('needed_for', '?')})")
            else:
                lines.append(f"  - {g}")

    return "\n".join(lines) if lines else "No mastery data in profile."


def _compute_text_attempt_scores(
    questions: list[dict], attempts: list[TextAttempt]
) -> list[TextAttempt]:
    """For MCQ text attempts: compute is_correct + score deterministically
    from the canonical correct_answer. Mutates a copy and returns it; the
    LLM never grades MCQs in text mode.

    Skipped questions and non-MCQ questions get score=0.0, is_correct=None.
    """
    qmap = {q.get("question_id"): q for q in questions}
    out: list[TextAttempt] = []
    for att in attempts:
        q = qmap.get(att.question_id) or {}
        qtype = q.get("question_type", "multiple_choice")
        new = att.model_copy(deep=True)
        if qtype == "multiple_choice":
            correct = (q.get("correct_answer") or "").strip().upper()[:1]
            picked = (att.selected_option or "").strip().upper()[:1]
            if not picked:
                new.is_correct = None
                new.score = 0.0
            else:
                ok = picked == correct
                new.is_correct = ok
                new.score = 1.0 if ok else 0.0
        else:
            # Non-MCQ — leave undetermined; LLM can fill feedback but score=0
            new.is_correct = None
            new.score = 0.0
        out.append(new)
    return out


_PASSAGE_FIELDS = ("context", "passage_text", "image_key", "image_url")


def _questions_json_for_prompt(questions: list[dict]) -> str:
    """Questions for the text-mode prompt, with each passage sent once.

    Mock questions repeat their passage in both `context` and
    `passage_text`, so a 120-question mock would send every passage about
    ten times. Here passages go in a separate map keyed by `passage_id`
    and questions keep only the id, plus an explicit 0-based
    `question_index`.
    """
    passages: dict[str, dict] = {}
    slim: list[dict] = []
    for i, q in enumerate(questions):
        pid = q.get("passage_id")
        if pid and pid not in passages:
            passages[pid] = {
                "section": q.get("section"),
                "chapter": q.get("passage_chapter"),
                "title": q.get("passage_section"),
                "text": q.get("passage_text") or q.get("context") or "",
            }
        item = {k: v for k, v in q.items() if k not in _PASSAGE_FIELDS}
        if not pid and q.get("context"):
            item["context"] = q["context"]
        item["question_index"] = i
        slim.append(item)
    return json.dumps({"passages": passages, "questions": slim}, indent=2, default=str)


def _format_text_attempts(attempts: list[TextAttempt]) -> str:
    """Compact JSON dump of attempts for the LLM prompt. We drop None
    fields so behavioural-signal columns the runner didn't fill in
    don't add noise."""
    payload = []
    for a in attempts:
        d = a.model_dump(exclude_none=True)
        # Always include score + is_correct so LLM can reference them
        d.setdefault("score", 0.0)
        d.setdefault("is_correct", None)
        payload.append(d)
    return json.dumps(payload, indent=2, default=str)


def _seed_text_report_from_attempts(
    input_data: CorrectionInput, scored_attempts: list[TextAttempt]
) -> dict:
    """Build the deterministic skeleton of a CorrectionReport from the
    server-computed scores. The LLM's job is to fill in qualitative
    fields (feedback, strengths, weaknesses, overall_feedback,
    study_recommendations, per-passage feedback, per-concept feedback).
    """
    qmap = {q.get("question_id"): q for q in input_data.questions}
    qres: list[dict] = []
    bloom_scores: dict[str, list[float]] = {}
    diff_pairs: list[tuple[str, float]] = []
    concept_scores: dict[str, list[float]] = {}

    for att in scored_attempts:
        q = qmap.get(att.question_id) or {}
        qres.append({
            "question_index": att.question_index,
            "question_text": q.get("text", ""),
            "section": q.get("section"),
            "bloom_level": q.get("bloom_level", ""),
            "difficulty": q.get("difficulty", ""),
            "user_answer_summary": (
                f"Picked {att.selected_option}"
                if att.selected_option else "Skipped"
            ),
            "is_correct": att.is_correct,
            "score": att.score,
            "feedback": "",            # LLM fills
            "key_points_covered": [],  # LLM fills
            "key_points_missed": [],   # LLM fills
            "improvement_tips": "",    # LLM fills
        })
        bl = (q.get("bloom_level") or "").lower()
        if bl:
            bloom_scores.setdefault(bl, []).append(att.score)
        diff_pairs.append((q.get("difficulty") or "", att.score))
        for c in q.get("tested_concepts") or []:
            concept_scores.setdefault(c, []).append(att.score)

    total = (sum(a.score for a in scored_attempts) / len(scored_attempts) * 100) if scored_attempts else 0.0
    n_correct = sum(1 for a in scored_attempts if a.is_correct is True)
    attempted = sum(1 for a in scored_attempts if a.selected_option)

    bloom = {}
    for level in ("remember", "understand", "apply", "analyze", "evaluate", "create"):
        if level in bloom_scores:
            bloom[level] = round(sum(bloom_scores[level]) / len(bloom_scores[level]) * 100, 1)
        else:
            bloom[level] = None

    difficulty = _difficulty_scores(diff_pairs)

    marks: dict = {}
    if input_data.exam_type.startswith("clat"):
        n_wrong = sum(1 for a in scored_attempts if a.is_correct is False)
        marks = {
            "marks_obtained": round(n_correct * CLAT_MARKS_CORRECT + n_wrong * CLAT_MARKS_WRONG, 2),
            "max_marks": len(scored_attempts) * CLAT_MARKS_CORRECT,
            "questions_wrong": n_wrong,
        }

    concept_results = [
        {
            "concept": name,
            "questions_tested": len(scores),
            "avg_score": round(sum(scores) / len(scores), 3),
            "demonstrated": (sum(scores) / len(scores)) >= 0.5,
            "feedback": "",   # LLM fills
        }
        for name, scores in concept_scores.items()
    ]

    return {
        "exam_id": input_data.exam_id,
        "user_id": input_data.user_id,
        "total_score": round(total, 1),
        "questions_attempted": attempted,
        "questions_correct": n_correct,
        "bloom_breakdown": bloom,
        **difficulty,
        **marks,
        "question_results": qres,
        "passage_breakdowns": [],  # LLM fills for CLAT
        "concept_results": concept_results,
        "strengths": [],
        "weaknesses": [],
        "overall_feedback": "",
        "study_recommendations": [],
    }


def _generate_text_correction(input_data: CorrectionInput) -> CorrectionReport:
    """Text-mode correction. Server scores MCQs deterministically; LLM
    contributes only qualitative analysis.

    Why this exists: the prior text path fed a synthesized voice
    transcript through the voice prompt, which (a) wasted LLM tokens
    redoing trivial letter-match grading, (b) was inconsistent on
    aggregates because the LLM sometimes "graded" the synthetic
    transcript differently, and (c) ignored the structured timing /
    flag / revisit signals the runner already captures.
    """
    if not input_data.text_attempts:
        raise ValueError("text interface requires text_attempts")

    # 1. Server-side: compute is_correct + score per attempt
    scored = _compute_text_attempt_scores(input_data.questions, input_data.text_attempts)

    # 2. Seed the deterministic skeleton (scores + aggregates filled)
    seed = _seed_text_report_from_attempts(input_data, scored)

    # 3. Build the qualitative prompt
    student_profile = _format_student_profile(input_data.student_persona)
    output_schema = CorrectionReport.model_json_schema()
    is_clat = input_data.exam_type.startswith("clat")
    prompt_template = CLAT_TEXT_CORRECTION_PROMPT if is_clat else TEXT_CORRECTION_PROMPT

    prompt = prompt_template.format(
        student_profile=student_profile,
        questions_json=_questions_json_for_prompt(input_data.questions),
        attempts_json=_format_text_attempts(scored),
        output_schema=json.dumps(output_schema, indent=2),
    )

    print(f"📝 [text] Generating correction for exam {input_data.exam_id}...")
    print(f"   exam_type={input_data.exam_type}  questions={len(input_data.questions)}  "
          f"attempts={len(scored)}  attempted={seed['questions_attempted']}  "
          f"correct={seed['questions_correct']}  total={seed['total_score']}%")

    call_llm = llm.bind(max_tokens=CORRECTION_MAX_TOKENS_CLAT) if is_clat else llm
    response = call_llm.invoke(prompt)

    try:
        content = response.content.strip()
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        content = content.strip()
        llm_data = json.loads(content)
    except json.JSONDecodeError as e:
        print(f"❌ Failed to parse LLM text-mode response: {e}")
        print(f"   Raw response (first 500 chars): {response.content[:500]}")
        # Fall through to a report built from the deterministic seed alone.
        llm_data = {}

    # 4. Merge: deterministic numbers WIN; qualitative fields come from LLM
    merged = dict(seed)

    # Per-question: keep deterministic score/is_correct/user_answer_summary,
    # accept LLM's feedback/improvement_tips/key_points_covered/missed.
    llm_results = llm_data.get("question_results") or []
    offset = _index_offset([qr.get("question_index") for qr in llm_results], len(input_data.questions))
    llm_qres = {
        qr["question_index"] - offset: qr
        for qr in llm_results if isinstance(qr.get("question_index"), int)
    }
    for i, qr in enumerate(merged["question_results"]):
        idx = qr["question_index"]
        from_llm = llm_qres.get(idx, {})
        qr["feedback"] = from_llm.get("feedback", "") or qr["feedback"]
        qr["key_points_covered"] = from_llm.get("key_points_covered") or qr["key_points_covered"]
        qr["key_points_missed"] = from_llm.get("key_points_missed") or qr["key_points_missed"]
        qr["improvement_tips"] = from_llm.get("improvement_tips", "") or qr["improvement_tips"]
        # If LLM produced a richer summary, prefer it
        if from_llm.get("user_answer_summary"):
            qr["user_answer_summary"] = from_llm["user_answer_summary"]

    # Passage breakdowns: LLM-authored; fall back to empty list
    merged["passage_breakdowns"] = llm_data.get("passage_breakdowns") or []

    # Concept results: keep deterministic stats but layer in LLM feedback per concept
    llm_concepts = {c.get("concept"): c for c in (llm_data.get("concept_results") or [])}
    for cr in merged["concept_results"]:
        fb = (llm_concepts.get(cr["concept"]) or {}).get("feedback", "")
        cr["feedback"] = fb

    # Overall analysis: LLM-authored
    merged["strengths"] = llm_data.get("strengths") or []
    merged["weaknesses"] = llm_data.get("weaknesses") or []
    merged["overall_feedback"] = llm_data.get("overall_feedback") or "Report generated successfully."
    merged["study_recommendations"] = llm_data.get("study_recommendations") or []

    # Metadata
    merged["generated_at"] = datetime.utcnow().isoformat()
    merged["model_used"] = f"{CORRECTION_MODEL.split('/')[-1]} (text-mode, deterministic scoring)"

    return CorrectionReport(**merged)


def generate_correction_report(input_data: CorrectionInput) -> CorrectionReport:
    """
    Generate a detailed correction report using CORRECTION_MODEL (Kimi-K2.6).

    Two paths:
    - voice (default): LLM grades from the message transcript.
    - text: server pre-computes deterministic scores from
      `text_attempts`; the LLM only contributes qualitative output
      (feedback, strengths, recommendations, passage/concept analysis).

    Args:
        input_data: CorrectionInput. For voice exams, `messages` must be
            populated. For text exams, `interface="text"` and
            `text_attempts` must be populated.

    Returns:
        CorrectionReport with full analysis.
    """
    if input_data.interface == "text":
        return _generate_text_correction(input_data)

    # ────────────────────────── VOICE PATH (existing) ──────────────────────────
    # Format student profile from checkpoint persona snapshot
    student_profile = _format_student_profile(input_data.student_persona)

    # Build the prompt
    output_schema = CorrectionReport.model_json_schema()

    # Format timing data
    if input_data.time_per_question:
        time_lines = []
        for idx, data in sorted(input_data.time_per_question.items(), key=lambda x: int(x[0])):
            time_lines.append(
                f"Q{int(idx)+1}: {data.get('actual_secs', '?')}s actual / {data.get('expected_secs', '?')}s expected — {data.get('status', 'unknown')}"
            )
        time_data = "Per-question timing (use to note rushed or struggled questions):\n" + "\n".join(time_lines)
    else:
        time_data = "No timing data available."

    # Select prompt based on exam type
    is_clat = input_data.exam_type.startswith("clat")
    prompt_template = CLAT_CORRECTION_PROMPT if is_clat else CORRECTION_PROMPT

    prompt = prompt_template.format(
        student_profile=student_profile,
        questions_json=json.dumps(input_data.questions, indent=2, default=str),
        time_data=time_data,
        conversation=format_conversation(input_data.messages),
        output_schema=json.dumps(output_schema, indent=2)
    )

    print(f"📝 Generating correction report for exam {input_data.exam_id}...")
    print(f"   Exam type: {input_data.exam_type}, Questions: {len(input_data.questions)}, Messages: {len(input_data.messages)}")

    # CLAT reports are larger (passage breakdowns + concept results) — use higher token limit
    call_llm = llm.bind(max_tokens=CORRECTION_MAX_TOKENS_CLAT) if is_clat else llm

    response = call_llm.invoke(prompt)
    
    # Parse JSON response
    try:
        # Handle potential markdown code blocks
        content = response.content.strip()
        if content.startswith("```"):
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
        content = content.strip()
        
        report_data = json.loads(content)
        
        # Add metadata
        report_data["exam_id"] = input_data.exam_id
        report_data["user_id"] = input_data.user_id
        report_data["generated_at"] = datetime.utcnow().isoformat()
        report_data["model_used"] = CORRECTION_MODEL.split("/")[-1]

        report = CorrectionReport(**report_data)
        _normalize_question_indexes(report.question_results, len(input_data.questions))

        # Post-process: recalculate aggregate scores from individual question scores
        # (don't trust LLM aggregation — it gave 100/100 in beta when it shouldn't have)
        if report.question_results:
            recalculated = sum(qr.score for qr in report.question_results) / len(report.question_results) * 100
            if abs(report.total_score - recalculated) > 5:
                print(f"⚠️ Score mismatch: LLM={report.total_score}, recalculated={recalculated:.1f}")
            report.total_score = round(recalculated, 1)

            # questions_correct = correct option selected (score >= 0.5 means at least the right letter)
            report.questions_correct = sum(1 for qr in report.question_results if qr.score >= 0.5)

            # Recalculate bloom breakdown from actual question scores
            bloom_scores: dict[str, list[float]] = {}
            for qr in report.question_results:
                bloom_scores.setdefault(qr.bloom_level.lower(), []).append(qr.score)
            for level in ("remember", "understand", "apply", "analyze", "evaluate", "create"):
                if level in bloom_scores:
                    avg = sum(bloom_scores[level]) / len(bloom_scores[level]) * 100
                    setattr(report.bloom_breakdown, level, round(avg, 1))

        # Recalculate difficulty breakdown (untested levels come back None)
        for attr, value in _difficulty_scores(
            [(qr.difficulty, qr.score) for qr in report.question_results]
        ).items():
            setattr(report, attr, value)

        # Post-process: null out untested bloom levels so they show
        # "Not tested" instead of a misleading 0%
        tested_blooms = {qr.bloom_level.lower() for qr in report.question_results if qr.bloom_level}
        for level in ("remember", "understand", "apply", "analyze", "evaluate", "create"):
            if level not in tested_blooms:
                setattr(report.bloom_breakdown, level, None)

        return report
        
    except (json.JSONDecodeError, ValidationError) as e:
        print(f"❌ Failed to parse Kimi response: {e}")
        print(f"   Raw response: {response.content[:500]}...")
        raise CorrectionGenerationError(f"unparseable correction response: {e}") from e


# ============ Test ============

if __name__ == "__main__":
    # Test with mock data
    test_input = CorrectionInput(
        exam_id="test_exam_1",
        qp_id="qp1",
        user_id="user_123",
        thread_id="thread_123",
        mode="exam",
        total_questions=2,
        questions=[
            {
                "text": "What is the chemical formula of water?",
                "correct_answer": "H2O",
                "key_points": ["hydrogen", "oxygen", "2 hydrogen atoms", "1 oxygen atom"],
                "bloom_level": "remember",
                "difficulty": "basic",
                "question_type": "short_answer"
            },
            {
                "text": "Explain the process of photosynthesis",
                "correct_answer": "Photosynthesis converts CO2 and water into glucose using sunlight",
                "key_points": ["carbon dioxide", "water", "glucose", "sunlight", "chlorophyll", "oxygen released"],
                "bloom_level": "understand",
                "difficulty": "intermediate",
                "question_type": "long_answer"
            }
        ],
        messages=[
            {"type": "ai", "content": "Welcome to your exam. Question 1: What is the chemical formula of water?"},
            {"type": "human", "content": "H2O, it has 2 hydrogen and 1 oxygen"},
            {"type": "ai", "content": "Answer recorded. Ready for the next question?"},
            {"type": "human", "content": "Yes"},
            {"type": "ai", "content": "Question 2: Explain the process of photosynthesis"},
            {"type": "human", "content": "Plants use sunlight to convert carbon dioxide into glucose. They also release oxygen."},
            {"type": "ai", "content": "Answer recorded. That was the last question."},
        ]
    )
    
    report = generate_correction_report(test_input)
    print("\n=== CORRECTION REPORT ===")
    print(report.model_dump_json(indent=2))
