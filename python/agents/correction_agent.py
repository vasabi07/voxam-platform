"""
Correction Agent using Kimi-K2-Thinking for deep exam analysis.

This agent:
1. Receives exam conversation + question paper
2. Analyzes each answer against correct_answer and key_points
3. Calculates Bloom's taxonomy and difficulty breakdowns
4. Generates detailed feedback and recommendations
"""
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
import json
import os
from dotenv import load_dotenv

load_dotenv()

# Kimi-K2-Thinking via DeepInfra
llm = ChatOpenAI(
    model="moonshotai/Kimi-K2-Thinking",
    base_url="https://api.deepinfra.com/v1/openai",
    api_key=os.getenv("DEEPINFRA_API_KEY"),
    temperature=0.3,
    max_tokens=8000,
)


# ============ Schemas ============

class BloomBreakdown(BaseModel):
    remember: Optional[float] = Field(default=None, description="Score % for remember-level questions (None = not tested)")
    understand: Optional[float] = Field(default=None, description="Score % for understand-level questions (None = not tested)")
    apply: Optional[float] = Field(default=None, description="Score % for apply-level questions (None = not tested)")
    analyze: Optional[float] = Field(default=None, description="Score % for analyze-level questions (None = not tested)")
    evaluate: Optional[float] = Field(default=None, description="Score % for evaluate-level questions (None = not tested)")
    create: Optional[float] = Field(default=None, description="Score % for create-level questions (None = not tested)")


class QuestionResult(BaseModel):
    question_index: int
    question_text: str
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

    # Meta
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    model_used: str = "Kimi-K2-Thinking"


class CorrectionInput(BaseModel):
    exam_id: str
    qp_id: str
    user_id: str
    thread_id: str
    mode: str = "exam"
    exam_type: str = "general"  # "general" or "clat_legal_reasoning"
    questions: list[dict]  # From QP in Redis
    messages: list[dict]   # From conversation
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
- **Note probing behavior**: If the agent probed and the student improved their answer, credit the final reasoning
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


def generate_correction_report(input_data: CorrectionInput) -> CorrectionReport:
    """
    Generate a detailed correction report using Kimi-K2-Thinking.

    Args:
        input_data: CorrectionInput with questions and conversation

    Returns:
        CorrectionReport with full analysis
    """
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
    call_llm = llm.bind(max_tokens=16000) if is_clat else llm

    # Call Kimi-K2-Thinking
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
        report_data["model_used"] = "Kimi-K2-Thinking"

        report = CorrectionReport(**report_data)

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

            # Recalculate difficulty breakdown
            diff_scores: dict[str, list[float]] = {}
            for qr in report.question_results:
                diff_scores.setdefault(qr.difficulty.lower(), []).append(qr.score)
            for key, attr in [("foundation", "basic_score"), ("intermediate", "intermediate_score"), ("advanced", "advanced_score")]:
                if key in diff_scores:
                    avg = sum(diff_scores[key]) / len(diff_scores[key]) * 100
                    setattr(report, attr, round(avg, 1))

        # Post-process: null out untested bloom levels and difficulty scores
        # so they show "Not tested" instead of a misleading 0%
        tested_blooms = set()
        tested_difficulties = set()
        for qr in report.question_results:
            if qr.bloom_level:
                tested_blooms.add(qr.bloom_level.lower())
            if qr.difficulty:
                tested_difficulties.add(qr.difficulty.lower())

        for level in ("remember", "understand", "apply", "analyze", "evaluate", "create"):
            if level not in tested_blooms:
                setattr(report.bloom_breakdown, level, None)

        if "basic" not in tested_difficulties:
            report.basic_score = None
        if "intermediate" not in tested_difficulties:
            report.intermediate_score = None
        if "advanced" not in tested_difficulties:
            report.advanced_score = None

        return report
        
    except json.JSONDecodeError as e:
        print(f"❌ Failed to parse Kimi response: {e}")
        print(f"   Raw response: {response.content[:500]}...")
        
        # Return a fallback report
        return CorrectionReport(
            exam_id=input_data.exam_id,
            user_id=input_data.user_id,
            total_score=0.0,
            questions_attempted=0,
            questions_correct=0,
            bloom_breakdown=BloomBreakdown(),
            overall_feedback="Failed to generate report. Please try again.",
            strengths=["Report generation failed"],
            weaknesses=["Unable to analyze responses"],
            study_recommendations=["Retake the exam for analysis"],
        )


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
