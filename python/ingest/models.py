"""Data models shared across the ingestion pipeline."""
from pydantic import BaseModel, Field
from typing import List, Optional, Dict
from enum import Enum


class BloomLevel(str, Enum):
    REMEMBER = "remember"
    UNDERSTAND = "understand" 
    APPLY = "apply"
    ANALYZE = "analyze"
    EVALUATE = "evaluate"
    CREATE = "create"

class Difficulty(str, Enum):
    BASIC = "basic"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"

class QuestionType(str, Enum):
    LONG_ANSWER = "long_answer"
    MULTIPLE_CHOICE = "multiple_choice"

class Question(BaseModel):
    """
    Question model - simplified for efficiency.

    key_points is the core grading data. The correction_agent generates
    explanations, model answers, and rubrics at runtime from key_points + content_block.

    spoken_text and spoken_options are pre-computed because questions are read verbatim
    (not rephrased by LLM like content blocks).
    """
    # Core question data
    text: str = Field(description="The question text")
    bloom_level: BloomLevel = Field(description="Bloom's taxonomy level")
    difficulty: Difficulty = Field(description="Question difficulty level")
    question_type: QuestionType = Field(description="Question type (mcq or long_answer)")
    expected_time: int = Field(description="Expected time to answer in seconds")

    # THE CORE GRADING DATA - correction_agent uses this
    key_points: List[str] = Field(description="Key points the answer should cover (2-4 items)")

    # MCQ only
    options: Optional[List[str]] = Field(default=None, description="MCQ options [A, B, C, D]")
    correct_answer: Optional[str] = Field(default=None, description="Correct option letter (A/B/C/D)")

    # TTS support (questions are read verbatim, not rephrased by LLM)
    spoken_text: Optional[str] = Field(default=None, description="TTS-optimized question text (equations as words)")
    spoken_options: Optional[List[str]] = Field(default=None, description="TTS-optimized options for MCQ")

    # Concept tagging - which specific concepts this question tests
    tested_concepts: List[str] = Field(default_factory=list, description="Concept names this question specifically tests (1-3)")

    # Image/figure fields for multimodal questions
    figure_ref: Optional[int] = Field(default=None, description="Figure number referenced (1, 2, etc.) - links to figure_map")
    image_key: Optional[str] = Field(default=None, description="R2 file_key for question image — signed at session start, persisted on Question node")
    image_url: Optional[str] = Field(default=None, description="Transient runtime field — signed URL populated at /start-exam-session. NOT persisted on Question node.")
    image_description: Optional[str] = Field(default=None, description="Factual description of image for LLM context")

class QuestionSet(BaseModel):
    """Container for all questions generated from a content block"""
    long_answer_questions: List[Question] = Field(description="Long answer questions")
    multiple_choice_questions: List[Question] = Field(description="Multiple choice questions") 
    total_questions: int = Field(description="Total number of questions")

class ContentBlock:
    """
    Enhanced content block with rich metadata for educational content.

    NOTE: No spoken_content field here - TTS preprocessing happens at RUNTIME
    on LLM output in realtime_base.py (LLM rephrases content anyway).
    """
    def __init__(self):
        # Core content
        self.chunk_index: int = 0
        self.text_content: str = ""
        self.combined_context: str = ""

        # Legacy fields (still used)
        self.related_tables: List[str] = []
        self.image_captions: List[str] = []
        self.table_descriptions: List[str] = []

        # Questions and embeddings
        self.questions: List[Question] = []
        self.embeddings: List[float] = []
        self.meta: dict = {}

        # Page tracking
        self.page_number: int = 1
        self.page_start: int = 1
        self.page_end: int = 1
        self.bbox: Optional[List[float]] = None  # [x1, y1, x2, y2] for scroll-to

        # Hierarchy (populated by LLM structuring phase)
        self.chapter_title: Optional[str] = None
        self.section_title: Optional[str] = None
        self.heading_level: int = 0  # 1=chapter, 2=section, 3=subsection

        # Image fields
        self.image_urls: List[str] = []
        self.image_descriptions: List[str] = []
        self.figure_map: Dict[int, dict] = {}  # {figure_num: {"url", "description", "page"}}

        # NEW: Content type classification
        # Values: definition, example, theorem, proof, procedure, code, equation, narrative
        self.content_type: str = "narrative"

        # NEW: Extracted structured content
        self.definitions: List[Dict[str, str]] = []  # [{"term": ..., "definition": ...}]
        self.procedure_steps: List[str] = []  # ["Step 1: ...", "Step 2: ..."]
        self.equations: List[Dict[str, str]] = []  # [{"latex": ..., "spoken": ..., "context": ...}]
        self.code_blocks: List[Dict[str, str]] = []  # [{"language": ..., "code": ..., "description": ...}]

        # NEW: Enhanced tables (structured, not just descriptions)
        self.tables: List[Dict] = []  # [{"headers": [], "rows": [[]], "description": ..., "spoken": ...}]

        # NEW: Image type classification
        self.image_types: List[str] = []  # ["circuit", "anatomy", "graph", "flowchart", ...]

        # Concepts extracted for student memory graph
        self.concepts: List[dict] = []  # [{"name": ..., "type": ..., "description": ..., "difficulty_level": ..., "prerequisites": [...]}]

        # STT keyterms — proper nouns, jargon, foreign terms — to boost
        # Deepgram Flux during voice exams. Co-extracted with concepts in
        # the same LLM call; consumed at exam runtime via
        # services.exam_keyterms.keyterms_for_question (passage-level source).
        self.stt_keyterms: List[str] = []

        # Contextual Retrieval (Anthropic): a 2-3 sentence LLM-generated hint
        # that situates this chunk inside the larger document. Prepended to
        # combined_context before embedding so retrieval can match paraphrased
        # or cross-section queries.
        self.context_prefix: str = ""
