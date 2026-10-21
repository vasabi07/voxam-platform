"""
this is the question paper generation agent.
retrieve all questions from the graphdb with the document info from user with duration form details. 
form a object with questions with their block content 
"""

from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field
from neo4j import GraphDatabase
from langgraph.graph import StateGraph, END
from langgraph.graph.state import CompiledStateGraph
from langchain.chat_models import init_chat_model
from dotenv import load_dotenv
import os
import json

from agents.exam_agent import REDIS_URI
load_dotenv()

# Neo4j connection details from environment
URI = os.getenv("NEO4J_URI")
NEO4J_USER = os.getenv("NEO4J_USER")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")

if not all([URI, NEO4J_USER, NEO4J_PASSWORD]):
    raise ValueError("Missing required Neo4j environment variables: NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD")

AUTH = (NEO4J_USER, NEO4J_PASSWORD)

llm = init_chat_model(model="gpt-4.1",temperature=0)

def get_database_driver():
    """Get Neo4j driver"""
    try:
        driver = GraphDatabase.driver(URI, auth=AUTH)
        # Test the connection
        with driver.session() as session:
            session.run("RETURN 1")
        print("✅ Connected to Neo4j AuraDB")
        return driver
    except Exception as e:
        print(f"❌ Cannot connect to Neo4j AuraDB: {e}")
        raise e

class QuestionGroupResponse(BaseModel):
    """Response containing questions grouped by context"""
    question_groups: List[Dict[str, Any]] = Field(description="List of question groups, each with shared context and questions")
    total_questions: int = Field(description="Total number of questions across all groups")
    total_estimated_time: int = Field(description="Total estimated time for all questions")
    
class QuestionPlanResponse(BaseModel):
    """Structured response for question paper planning"""
    selected_question_ids: List[str] = Field(description="List of question IDs selected for the question paper")
    total_estimated_time: int = Field(description="Total estimated time for all selected questions in minutes")
    reasoning: str = Field(description="Brief explanation of the selection strategy and balance achieved")
    question_type_distribution: Optional[Dict[str, int]] = Field(default={}, description="Count of each question type selected")
    bloom_level_distribution: Optional[Dict[str, int]] = Field(default={}, description="Count of each Bloom's taxonomy level")
    difficulty_distribution: Optional[Dict[str, int]] = Field(default={}, description="Count of each difficulty level")
class QPInputState(BaseModel):
    qp_id: str  # Generated from Next.js (meeting.id)
    document_id: str
    duration: int
    num_questions: Optional[int] = 10
    difficulty_levels: Optional[List[str]] = ["basic", "intermediate", "advanced"]
    question_types: Optional[List[str]] = ["long_answer", "multiple_choice"]
    bloom_levels: Optional[List[str]] = ["remember", "understand", "apply", "analyze", "evaluate"]
    type_of_qp: Optional[str] = "regular"

    # When set, plan_qp_generation queries this user's mastery graph and biases
    # selection toward concepts they were weak on in prior exams. None = anonymous
    # / non-adaptive (cold path — first-ever exam, scripts, /start-clat-beta-exam
    # which uses a pre-generated QP and doesn't run this workflow).
    user_id: Optional[str] = None

    # Workflow state
    all_questions_metadata: Optional[List[dict]] = []
    selected_question_ids: Optional[List[str]] = []
    selected_questions_with_content: Optional[List[dict]] = []
    grouped_questions: Optional[List[dict]] = []  # This will be our final output

    class Config:
        arbitrary_types_allowed = True


def get_all_questions_metadata(input_state: QPInputState):
    """
    Fetch lightweight question metadata for planning.
    Queries individual Question nodes linked to ContentBlocks.
    """
    print(f"📋 Fetching question metadata for document: {input_state.document_id}")

    driver = get_database_driver()
    with driver as session:
        query = """
        MATCH (d:Document {documentId: $document_id})
              -[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
        MATCH (q:Question {block_id: cb.block_id, doc_id: $document_id})
        RETURN
            q.question_id as question_id,
            q.expected_time as expected_time,
            q.bloom_level as bloom_level,
            q.difficulty as difficulty,
            q.question_type as question_type,
            coalesce(q.tested_concepts, []) as tested_concepts,
            cb.block_id as chunk_id,
            coalesce(cb.chunk_index, 0) as chunk_index,
            cb.chapter_title as chapter_title,
            cb.section_title as section_title
        ORDER BY cb.chunk_index
        """

        result = session.execute_query(
            query,
            document_id=input_state.document_id
        )

        questions_metadata = []
        for record in result.records:
            try:
                # Apply filters
                if input_state.difficulty_levels and record.get("difficulty") not in input_state.difficulty_levels:
                    continue
                if input_state.question_types and record.get("question_type") not in input_state.question_types:
                    continue
                if input_state.bloom_levels and record.get("bloom_level") not in input_state.bloom_levels:
                    continue

                questions_metadata.append({
                    "question_id": record.get("question_id", ""),
                    "expected_time": record.get("expected_time", 5),
                    "bloom_level": record.get("bloom_level", "remember"),
                    "difficulty": record.get("difficulty", "basic"),
                    "question_type": record.get("question_type", "multiple_choice"),
                    "tested_concepts": record.get("tested_concepts") or [],
                    "chunk_id": record.get("chunk_id", ""),
                    "chunk_index": record.get("chunk_index", 0),
                    "chapter_title": record.get("chapter_title", ""),
                    "section_title": record.get("section_title", ""),
                })
            except Exception as e:
                print(f"⚠️ Error processing record: {e}")
                continue
        
        print(f"✅ Found {len(questions_metadata)} questions matching criteria")
        
        # Update state
        input_state.all_questions_metadata = questions_metadata
        return input_state


def get_selected_questions_with_content(input_state: QPInputState):
    """
    Fetch full question content for selected questions only.
    Queries individual Question nodes with their ContentBlock context.
    """
    if not input_state.selected_question_ids:
        print("⚠️ No questions selected yet")
        return input_state

    print(f"📄 Fetching full content for {len(input_state.selected_question_ids)} selected questions")

    driver = get_database_driver()
    with driver as session:
        query = """
        MATCH (q:Question)
        WHERE q.question_id IN $selected_ids AND q.doc_id = $document_id
        MATCH (cb:ContentBlock {block_id: q.block_id})
        RETURN
            q.question_id as question_id,
            q.text as text,
            q.options as options,
            q.correct_answer as correct_answer,
            q.key_points as key_points,
            q.expected_time as expected_time,
            q.bloom_level as bloom_level,
            q.difficulty as difficulty,
            q.question_type as question_type,
            q.image_key as image_key,
            q.image_description as image_description,
            q.figure_ref as figure_ref,
            coalesce(cb.combined_context, '') as context_content,
            coalesce(cb.chunk_index, 0) as chunk_index,
            cb.block_id as chunk_id,
            coalesce(cb.stt_keyterms, []) as stt_keyterms
        ORDER BY cb.chunk_index
        """

        result = session.execute_query(
            query,
            selected_ids=input_state.selected_question_ids,
            document_id=input_state.document_id
        )

        questions_with_content = []
        for record in result.records:
            try:
                questions_with_content.append({
                    "question_id": record.get("question_id", ""),
                    "text": record.get("text", ""),
                    "options": record.get("options", []),
                    "correct_answer": record.get("correct_answer", ""),
                    "explanation": "",
                    "key_points": record.get("key_points", []),
                    "expected_time": record.get("expected_time", 0),
                    "bloom_level": record.get("bloom_level", ""),
                    "difficulty": record.get("difficulty", ""),
                    "question_type": record.get("question_type", ""),
                    "context_content": record.get("context_content", ""),
                    "chunk_index": record.get("chunk_index", 0),
                    "chunk_id": record.get("chunk_id", ""),
                    # image_key is the durable R2 file_key; image_url is minted
                    # per-session at /start-exam-session as a signed URL.
                    "image_key": record.get("image_key"),
                    "image_description": record.get("image_description"),
                    "figure_ref": record.get("figure_ref"),
                    "stt_keyterms": record.get("stt_keyterms") or [],
                })
            except Exception as e:
                print(f"⚠️ Error processing record: {e}")
                continue

        print(f"✅ Retrieved full content for {len(questions_with_content)} questions")
        
        # Update state
        input_state.selected_questions_with_content = questions_with_content
        return input_state


# ──────────────────────────────────────────────────────────────────────
# Mastery-aware bias (Track 3)
# ──────────────────────────────────────────────────────────────────────
# After every exam, the correction pipeline updates a per-user mastery
# graph in Neo4j: (:User)-[:HAS_MASTERY]->(:Concept) with rolling avg
# scores, trends, and a forgetting-curve decay. When a user generates a
# new QP, we read that graph and bias selection toward concepts they
# were weak on. Cold path (user_id=None or no prior history) skips this
# entirely and uses the LLM's default content-coverage strategy.
#
# Strategy: 40% **quota** (not just preference). We split the candidate
# pool into a "priority" bucket (questions whose tested_concepts overlap
# the user's weak concepts) and a "rest" bucket, then enforce that
# >=ceil(0.4 * num_questions) selections come from the priority bucket.
# Quota was picked over pure preference because preference is too soft
# to verify or demo — see TECH_DEBT / track-3 notes.
MASTERY_QUOTA_FRACTION = 0.4


def _split_pool_by_weakness(metadata: list, weak_concept_names: list) -> tuple:
    """Split the candidate question pool into (priority, rest) based on
    whether each question's tested_concepts intersects the user's weak set.
    Case-insensitive match. A question with no tested_concepts always goes
    to `rest` (we can't tell what it covers)."""
    weak_set = {c.lower() for c in weak_concept_names if c}
    if not weak_set:
        return [], metadata
    priority, rest = [], []
    for q in metadata:
        tested = {(c or "").lower() for c in (q.get("tested_concepts") or [])}
        if tested & weak_set:
            priority.append(q)
        else:
            rest.append(q)
    return priority, rest


def _enforce_quota(selected_ids: list, metadata_by_id: dict,
                   priority_ids: set, quota: int) -> list:
    """Post-hoc quota enforcement. If the LLM under-selected from the
    priority bucket, swap out lowest-priority picks for unused priority
    questions. Returns the adjusted id list (same length as input)."""
    if quota <= 0 or not priority_ids:
        return selected_ids

    selected_priority = [qid for qid in selected_ids if qid in priority_ids]
    if len(selected_priority) >= quota:
        return selected_ids

    needed = quota - len(selected_priority)
    selected_set = set(selected_ids)
    available_priority = [qid for qid in priority_ids if qid not in selected_set]

    if not available_priority:
        # Priority pool is exhausted — can't meet quota. Caller logs warning.
        return selected_ids

    take = available_priority[:needed]
    # Swap out non-priority selections from the tail (LLM ordering ≈ priority
    # within its own logic, so removing from the end is the least disruptive).
    out = list(selected_ids)
    swapped = 0
    for i in range(len(out) - 1, -1, -1):
        if swapped >= len(take):
            break
        if out[i] not in priority_ids:
            out[i] = take[swapped]
            swapped += 1
    return out


def _format_questions_by_chunk(questions_metadata):
    """Helper function to format questions grouped by chunk for the prompt"""
    chunks = {}
    for q in questions_metadata:
        chunk_id = q.get('chunk_id', 'unknown')
        chunk_index = q.get('chunk_index', 0)
        if chunk_id not in chunks:
            chunks[chunk_id] = {
                'chunk_index': chunk_index,
                'questions': []
            }
        chunks[chunk_id]['questions'].append({
            'id': q.get('question_id'),
            'type': q.get('question_type'),
            'difficulty': q.get('difficulty'),
            'bloom': q.get('bloom_level'),
            'time': q.get('expected_time')
        })
    
    # Format for prompt
    formatted = []
    for chunk_id in sorted(chunks.keys(), key=lambda x: chunks[x]['chunk_index']):
        chunk_info = chunks[chunk_id]
        formatted.append(f"Chunk {chunk_info['chunk_index']} ({chunk_id}): {len(chunk_info['questions'])} questions available")
        for q in chunk_info['questions'][:3]:  # Show first 3 as examples
            formatted.append(f"  - {q['id']}: {q['type']}, {q['difficulty']}, {q['bloom']}, {q['time']}min")
        if len(chunk_info['questions']) > 3:
            formatted.append(f"  - ... and {len(chunk_info['questions']) - 3} more")
    
    return "\n".join(formatted)


def plan_qp_generation(state: QPInputState) -> QPInputState:
    """
    Plan the question paper generation using AI with structured output:
    - Calculate time per question based on duration
    - Balance question types
    - Ensure content coverage across chunks
    - Apply difficulty distribution
    - Consider Bloom's taxonomy levels
    - Bias toward the user's weak concepts when mastery data is available
      (40% quota — see MASTERY_QUOTA_FRACTION).
    """
    import math

    print(f"📋 Planning question paper with {state.num_questions} questions for {state.duration} minutes")

    if not state.all_questions_metadata:
        print("⚠️ No questions metadata available for planning")
        state.selected_question_ids = []
        return state

    # ── Mastery-aware bias setup ────────────────────────────────────
    # Look up the user's weak concepts (if any) and pre-split the pool.
    # The LLM still does the actual selection — we just (a) tell it which
    # questions are priority, and (b) enforce a quota after the fact.
    persona = None
    priority_ids: set = set()
    quota = 0
    weak_concept_names: list = []
    if state.user_id:
        try:
            from services.mastery_service import get_student_persona_for_qp
            all_qids = [q["question_id"] for q in state.all_questions_metadata]
            persona = get_student_persona_for_qp(state.user_id, all_qids)
        except Exception as e:
            # Non-blocking — fall back to non-adaptive selection.
            print(f"⚠️ Persona lookup failed (non-blocking): {e}")
            persona = None

    if persona and persona.get("weak_concepts"):
        weak_concept_names = [c["name"] for c in persona["weak_concepts"]]
        priority_pool, _rest_pool = _split_pool_by_weakness(
            state.all_questions_metadata, weak_concept_names
        )
        priority_ids = {q["question_id"] for q in priority_pool}
        quota = max(1, math.ceil(MASTERY_QUOTA_FRACTION * state.num_questions))
        # Quota can't exceed what's actually available in the priority pool.
        quota = min(quota, len(priority_ids))
        print(
            f"🎯 Mastery bias active: {len(weak_concept_names)} weak concept(s), "
            f"{len(priority_ids)} priority question(s) available, quota={quota}"
        )
    else:
        if state.user_id:
            print("ℹ️  No prior mastery / weak concepts for this user — non-adaptive selection")

    # ── Build prompt ────────────────────────────────────────────────
    structured_llm = llm.with_structured_output(QuestionPlanResponse, method="function_calling")

    mastery_section = ""
    if quota > 0:
        # Show the LLM the priority question IDs explicitly. Limit to 30 to
        # keep prompt size sane on large pools (the post-hoc enforcer covers
        # any gaps anyway).
        sample_priority = list(priority_ids)[:30]
        mastery_section = f"""
    PERSONALIZATION — PRIOR MASTERY BIAS (HIGH PRIORITY):
    This student has prior weak performance on the following concepts:
      {', '.join(weak_concept_names[:10])}

    You MUST include AT LEAST {quota} questions whose tested_concepts overlap
    these weak concepts. Treat this as a hard quota — fill it before applying
    other balancing criteria. The remaining {state.num_questions - quota} questions
    should follow normal content-coverage / Bloom / difficulty balancing.

    PRIORITY QUESTION IDs (test the student's weak concepts — sample of up to 30):
      {sample_priority}
    """

    system_prompt = f"""
    You are an expert educational content planner.
    Given a pool of questions with metadata, select exactly {state.num_questions} questions for a question paper.

    CONSTRAINTS:
    - Total number of questions: {state.num_questions}
    - Total duration: {state.duration} minutes
    - Available questions: {len(state.all_questions_metadata)}
    {mastery_section}
    CRITICAL REQUIREMENT - CONTENT COVERAGE:
    You MUST ensure questions are distributed across DIFFERENT chunks/topics to provide comprehensive coverage.
    Avoid selecting all questions from just 1-2 chunks. Aim to include questions from at least {min(state.num_questions // 2, len(set(q['chunk_id'] for q in state.all_questions_metadata)))} different chunks.

    BALANCING GUIDELINES (in order of priority):
    1. **Mastery Bias** (if a quota is set above — HIGHEST priority)
    2. **Content Distribution**: Select from diverse chunks/topics
    3. **Time Management**: Ensure total estimated time ≤ {state.duration} minutes
    4. **Cognitive Skills**: Mix Bloom's taxonomy levels (remember, understand, apply, etc.)
    5. **Question Types**: Balance multiple choice vs long answer questions
    6. **Difficulty**: Include varied difficulty levels

    AVAILABLE QUESTIONS BY CHUNK:
    {_format_questions_by_chunk(state.all_questions_metadata)}

    STRATEGY:
    1. If a mastery quota is set, FIRST pick that many questions from the priority IDs.
    2. Then identify all unique chunks and select from each to ensure coverage.
    3. Ensure the selection covers the breadth of the document.
    4. Then apply other balancing criteria within those constraints.

    REQUIRED OUTPUT:
    - selected_question_ids: Array of exactly {state.num_questions} question IDs (ensure chunk diversity!)
    - total_estimated_time: Sum of expected_time for selected questions
    - reasoning: Explain your selection strategy focusing on content coverage
    - question_type_distribution: Count by type
    - bloom_level_distribution: Count by bloom level
    - difficulty_distribution: Count by difficulty

    Remember: A good question paper tests the student's knowledge across the entire document, not just a few sections!
    """

    try:
        # Get structured response from LLM
        planning_response = structured_llm.invoke(system_prompt)

        # Validate that selected question IDs exist in our metadata
        metadata_by_id = {q["question_id"]: q for q in state.all_questions_metadata}
        available_ids = set(metadata_by_id.keys())
        selected_ids = planning_response.selected_question_ids
        valid_ids = [qid for qid in selected_ids if qid in available_ids]
        invalid_ids = [qid for qid in selected_ids if qid not in available_ids]

        if invalid_ids:
            print(f"⚠️ Found {len(invalid_ids)} invalid question IDs, removing them")
            print(f"Invalid IDs: {invalid_ids[:3]}...")  # Show first 3

        # Post-hoc quota enforcement — if the LLM under-selected from the
        # priority bucket, swap in priority questions for non-priority picks.
        if quota > 0:
            priority_hits_pre = sum(1 for qid in valid_ids if qid in priority_ids)
            valid_ids = _enforce_quota(valid_ids, metadata_by_id, priority_ids, quota)
            priority_hits_post = sum(1 for qid in valid_ids if qid in priority_ids)
            if priority_hits_post < quota:
                print(
                    f"⚠️ Could not meet mastery quota ({priority_hits_post}/{quota}) — "
                    f"priority pool exhausted at {len(priority_ids)} questions"
                )
            elif priority_hits_post > priority_hits_pre:
                print(
                    f"🔁 Quota top-up: priority hits {priority_hits_pre} → {priority_hits_post} "
                    f"(quota={quota})"
                )
            else:
                print(f"🎯 Quota satisfied by LLM directly: {priority_hits_post}/{quota}")

        # Update state with only valid question IDs
        state.selected_question_ids = valid_ids

        # Print planning summary
        print(f"✅ Selected {len(state.selected_question_ids)} valid questions (out of {len(selected_ids)} requested)")
        print(f"📊 Estimated time: {planning_response.total_estimated_time} minutes")
        print(f"🎯 Question types: {planning_response.question_type_distribution}")
        print(f"🧠 Bloom levels: {planning_response.bloom_level_distribution}")
        print(f"📈 Difficulty: {planning_response.difficulty_distribution}")
        print(f"💡 Reasoning: {planning_response.reasoning}")

    except Exception as e:
        print(f"⚠️ AI planning failed, falling back to simple selection: {e}")
        # Fallback to simple selection — still honor the quota if we can.
        selected_count = min(state.num_questions, len(state.all_questions_metadata))
        if quota > 0 and priority_ids:
            priority_picks = [q for q in state.all_questions_metadata if q["question_id"] in priority_ids][:quota]
            remaining = [q for q in state.all_questions_metadata if q["question_id"] not in priority_ids]
            picks = priority_picks + remaining[: selected_count - len(priority_picks)]
        else:
            picks = state.all_questions_metadata[:selected_count]
        state.selected_question_ids = [q["question_id"] for q in picks]
        print(f"✅ Fallback: Selected {len(state.selected_question_ids)} questions")

    return state


def group_questions_by_context(state: QPInputState) -> QPInputState:
    """
    Group questions by their chunk context and convert to simplified format.
    Output format matches the simplified structure: {question_id, text, context}
    This is the final output ready for the exam agent.
    """
    print(f"📝 Grouping {len(state.selected_questions_with_content)} questions by context")
    
    if not state.selected_questions_with_content:
        print("⚠️ No questions to group")
        state.grouped_questions = []
        return state
    
    # Group questions by chunk_id
    context_groups = {}
    
    for question in state.selected_questions_with_content:
        chunk_id = question.get('chunk_id', 'unknown')
        
        if chunk_id not in context_groups:
            context_groups[chunk_id] = {
                'chunk_id': chunk_id,
                'chunk_index': question.get('chunk_index', 0),
                'context': question.get('context_content', ''),
                'questions': []
            }
        
        # Add question with ALL fields needed by exam agent
        question_data = {
            'question_id': question.get('question_id'),
            'text': question.get('text'),
            'question_type': question.get('question_type', 'long_answer'),
            'difficulty': question.get('difficulty', 'basic'),
            'bloom_level': question.get('bloom_level', 'remember'),
            'expected_time': question.get('expected_time', 5),
            'key_points': question.get('key_points', []),
            # MCQ-specific fields
            'options': question.get('options', []),
            'correct_answer': question.get('correct_answer', ''),
            'explanation': question.get('explanation', ''),
            # Image fields. image_url stays None here; /start-exam-session signs
            # it from image_key just before publishing the QP to Redis.
            'image_key': question.get('image_key'),
            'image_url': None,
            'image_description': question.get('image_description'),
            'figure_ref': question.get('figure_ref'),
            # Passage-level STT keyterms (denormalised from ContentBlock) so
            # realtime_exam.py can push them to Flux without a runtime DB hop.
            'stt_keyterms': question.get('stt_keyterms', []),
        }

        context_groups[chunk_id]['questions'].append(question_data)
    
    # Convert to flat list of questions for exam agent
    # Each question will have its own context, making it easy for Redis storage
    full_questions = []
    
    for group in sorted(context_groups.values(), key=lambda x: x['chunk_index']):
        for question in group['questions']:
            full_questions.append({
                'question_id': question['question_id'],
                'text': question['text'],
                'question_type': question['question_type'],
                'difficulty': question['difficulty'],
                'bloom_level': question['bloom_level'],
                'expected_time': question['expected_time'],
                'key_points': question['key_points'],
                'options': question['options'],
                'correct_answer': question['correct_answer'],
                'explanation': question['explanation'],
                'context': group['context'],  # Use the group's context for all questions
                # Image fields
                'image_key': question.get('image_key'),
                'image_url': question.get('image_url'),  # None here; signed at session start
                'image_description': question.get('image_description'),
                'figure_ref': question.get('figure_ref'),
                # Passage-level STT keyterms — same for every question in a chunk
                'stt_keyterms': question.get('stt_keyterms', []),
            })
    
    # Store as grouped questions
    state.grouped_questions = full_questions
    
    # Print summary
    total_questions = len(full_questions)
    mcq_count = sum(1 for q in full_questions if q['question_type'] == 'multiple_choice')
    long_answer_count = total_questions - mcq_count
    unique_contexts = len(set(q['context'] for q in full_questions))
    
    print(f"✅ Created {total_questions} questions ({mcq_count} MCQ, {long_answer_count} Long Answer)")
    print(f"📋 Unique contexts: {unique_contexts}")
    
    return state

def store_in_redis(state: QPInputState) -> QPInputState:
    """
    use the qp_id recieved from the user to store the final output in redis
    save as a json array of questions with their context
    """
    from redis import Redis
    qp_id = state.qp_id  # Use the qp_id from Next.js (meeting.id)

    # Use the imported REDIS_URI from environment (via exam_agent or os.getenv)
    # Parse the URI to get host/port if needed, or use from_url
    try:
        r = Redis.from_url(REDIS_URI, decode_responses=True)
        
        if not state.grouped_questions:
            print("⚠️ No grouped questions to store in Redis")
            return state    
            
        r.json().set(f"qp:{qp_id}:questions", '$', state.grouped_questions)
        r.expire(f"qp:{qp_id}:questions", 4 * 60 * 60)  # same TTL as the other QP writers
        print(f"✅ Stored {len(state.grouped_questions)} questions in Redis under qp_id: {qp_id}")
    except Exception as e:
        print(f"⚠️ Failed to store questions in Redis: {e}")
    
    return state


def store_in_postgres(state: QPInputState) -> QPInputState:
    """
    Update the QuestionPaper table in Supabase Postgres with:
      - status = 'READY'
      - questions = JSON array of grouped_questions
    
    This triggers the Supabase Realtime update that the frontend is listening to.
    """
    import json
    
    qp_id = state.qp_id
    
    if not state.grouped_questions:
        print("⚠️ No questions to store in Postgres")
        return state
    
    # Get Supabase credentials from environment
    supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
    supabase_service_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    
    if not supabase_url or not supabase_service_key:
        print("⚠️ Supabase credentials not found, skipping Postgres update")
        print("   Set NEXT_PUBLIC_SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env")
        return state
    
    try:
        from supabase import create_client
        
        supabase = create_client(supabase_url, supabase_service_key)
        
        # Update QuestionPaper with status=READY and questions JSON
        from lib.supabase_client import with_updated_at
        result = supabase.table("QuestionPaper").update(with_updated_at({
            "status": "READY",
            "questions": state.grouped_questions,  # Supabase handles JSON serialization
        })).eq("id", qp_id).execute()
        
        if result.data:
            print(f"✅ Updated QuestionPaper {qp_id} in Postgres with status=READY")
            print(f"   Questions count: {len(state.grouped_questions)}")
        else:
            print(f"⚠️ No rows updated for QuestionPaper {qp_id} - may not exist yet")
            
    except ImportError:
        print("⚠️ supabase-py not installed. Run: pip install supabase")
        print("   Falling back to psycopg2...")
        
        # Fallback to direct Postgres connection
        try:
            import psycopg2
            database_url = os.getenv("DATABASE_URL")
            
            if not database_url:
                print("⚠️ DATABASE_URL not found, cannot update Postgres")
                return state
            
            conn = psycopg2.connect(database_url)
            cursor = conn.cursor()
            
            cursor.execute(
                '''UPDATE "QuestionPaper" 
                   SET status = %s, questions = %s, "updatedAt" = NOW() 
                   WHERE id = %s''',
                ('READY', json.dumps(state.grouped_questions), qp_id)
            )
            conn.commit()
            cursor.close()
            conn.close()
            
            print(f"✅ Updated QuestionPaper {qp_id} via psycopg2")
            
        except Exception as e:
            print(f"❌ Failed to update Postgres via psycopg2: {e}")
            
    except Exception as e:
        print(f"❌ Failed to update QuestionPaper in Postgres: {e}")
    
    return state

# Create LangGraph workflow
def create_qp_workflow() -> CompiledStateGraph:
    """
    Create the LangGraph workflow for question paper generation
    """
    # Define the state graph
    workflow = StateGraph(QPInputState)
    
    # Add nodes
    workflow.add_node("fetch_metadata", get_all_questions_metadata)
    workflow.add_node("plan_generation", plan_qp_generation)
    workflow.add_node("fetch_content", get_selected_questions_with_content)
    workflow.add_node("group_questions", group_questions_by_context)
    workflow.add_node("store_redis", store_in_redis)
    workflow.add_node("store_postgres", store_in_postgres)
    
    # Define the workflow edges
    workflow.set_entry_point("fetch_metadata")
    workflow.add_edge("fetch_metadata", "plan_generation")
    workflow.add_edge("plan_generation", "fetch_content")
    workflow.add_edge("fetch_content", "group_questions")
    workflow.add_edge("group_questions", "store_redis")
    workflow.add_edge("store_redis", "store_postgres")
    workflow.add_edge("store_postgres", END)
    
    # Compile the workflow
    return workflow.compile()


# Example usage
if __name__ == "__main__":
    # Create workflow
    app = create_qp_workflow()
    
    # Example input state
    input_state = QPInputState(
        document_id="doc_6254073599723273478",  # Use your actual document ID
        duration=30,  # 30 minutes
        num_questions=8,
        difficulty_levels=["basic", "intermediate"],
        question_types=["long_answer", "multiple_choice"],
        bloom_levels=["remember", "understand", "apply"],
        type_of_qp="regular"
    )
    
    # Run the workflow
    try:
        result = app.invoke(input_state)
        print(f"\n🎉 Workflow completed!")
        print(f"📊 Total questions metadata fetched: {len(result.get('all_questions_metadata', []))}")
        print(f"🎯 Selected question IDs: {len(result.get('selected_question_ids', []))}")
        print(f"📄 Questions with content: {len(result.get('selected_questions_with_content', []))}")
        print(f"📋 Question groups created: {len(result.get('grouped_questions', []))}")
        
        # Print the final grouped structure - this is what the exam agent will receive
        if result.get('grouped_questions'):
            print(f"\n📋 FINAL OUTPUT FOR EXAM AGENT (Simplified Format):")
            for i, question in enumerate(result['grouped_questions'][:3]):  # Show first 3 questions
                print(f"\n   📖 Question {i+1}:")
                print(f"      ID: {question['question_id']}")
                print(f"      Text: {question['text'][:100]}...")
                print(f"      Context: {question['context'][:100]}...")
            
            if len(result['grouped_questions']) > 3:
                print(f"\n   ... and {len(result['grouped_questions']) - 3} more questions")
            
            print(f"\n✅ Ready for Redis storage: {len(result['grouped_questions'])} questions in simplified format")
        
    except Exception as e:
        print(f"❌ Workflow failed: {e}")
        import traceback
        traceback.print_exc()