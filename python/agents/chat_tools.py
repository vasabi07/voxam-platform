"""
Knowledge Tools for Agentic Chat Agent.
Provides tools for document search, graph queries, and question retrieval.

Tools:
- search_documents: Hybrid search (vector + keyword) for content retrieval
- query_structure: Text2Cypher for structural queries (chapters, sections, counts)
- get_questions: Retrieve generated questions from QuestionSet nodes

All tools use RunnableConfig to get user_id and doc_id from the thread_id.
"""

import os
import json
import random
from pathlib import Path
from typing import Optional, List
from langchain_core.tools import tool
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from dotenv import load_dotenv

load_dotenv()

# Import from existing modules
from retrieval import retrieve_context_with_sources, dynamic_budget_on
from ingestion_workflow import get_neo4j_driver


# ============================================================
# HELPER: EXTRACT USER CONTEXT FROM CONFIG
# ============================================================
def get_user_context_from_config(config: RunnableConfig) -> tuple[Optional[str], Optional[str]]:
    """
    Read user_id and doc_id from config["configurable"]. The /chat/stream
    handler in api.py puts them there explicitly when invoking the graph
    (looked up from the ChatThread row). thread_id is now just
    `chat-{thread_uuid}` and carries no scope information.
    """
    configurable = config.get("configurable", {}) if config else {}
    return configurable.get("user_id"), configurable.get("doc_id")

# LLM that writes the Cypher for query_structure. Was Groq llama-3.1-8b-instant, which Groq has shut
# down for non-enterprise keys; with GROQ_API_KEY empty the OpenAI client also fell back to
# OPENAI_API_KEY and sent it to api.groq.com. Now gpt-4.1-mini on OpenAI, the model used everywhere
# for the demo (docs/decisions/0026, 0028). CHAT_CYPHER_MODEL overrides it.
cypher_llm = ChatOpenAI(
    model=os.getenv("CHAT_CYPHER_MODEL", "gpt-4.1-mini"),
    api_key=os.getenv("OPENAI_API_KEY"),
    base_url="https://api.openai.com/v1",
    temperature=0,
    max_tokens=500
)

# ============================================================
# NEO4J SCHEMA FOR TEXT2CYPHER
# ============================================================
CYPHER_SCHEMA = """
Neo4j Schema for user's documents:

NODES:
- User {id: String}
- Document {documentId: String, title: String, source: String}
- ContentBlock {block_id: String, text_content: String, chapter_title: String, section_title: String, content_type: String, page_start: Int, page_end: Int}
- QuestionSet {questionset_id: String, questions: JSON String, total_count: Int, doc_id: String}
- Chapter {doc_id: String, title: String}
- Section {doc_id: String, title: String, chapter: String}

RELATIONSHIPS:
- (User)-[:UPLOADED]->(Document)
- (Document)-[:HAS_CONTENT_BLOCK]->(ContentBlock)
- (Document)-[:HAS_CHAPTER]->(Chapter)
- (Chapter)-[:HAS_SECTION]->(Section)
- (Chapter)-[:CONTAINS]->(ContentBlock)
- (Section)-[:CONTAINS]->(ContentBlock)
- (ContentBlock)-[:HAS_QUESTIONS]->(QuestionSet)

CONTENT_TYPES: narrative, definition, example, theorem, procedure, summary

CRITICAL RULES:
- Always filter by user_id for security: (u:User {id: $user_id})
- Use OPTIONAL MATCH when relationships might not exist
- Return meaningful aliases (AS chapter, AS section, etc.)
- NEVER use ORDER BY with columns not in RETURN when using DISTINCT
- When using RETURN DISTINCT, only ORDER BY columns that are in the RETURN clause
- Keep queries simple - prefer Chapter and Section nodes over ContentBlock for structure queries
"""

# ============================================================
# RETRIEVAL CORE — shared between the two search tools below
# ============================================================
_ASK_WORDS = {"what", "how", "why", "who", "whom", "when", "which", "where", "explain", "state", "describe", "define",
              "list", "give", "compare", "prove", "show", "find", "name", "write", "summarise", "summarize", "outline"}


def is_multi_part(text: str) -> bool:
    """True when a message holds two or more questions or tasks ("What is A, and how does B work?"): one search on
    it blends them. A clause counts when it starts with a question or instruction word."""
    clauses = re.split(r"\?|,\s*and\s+|\s+and\s+|,\s*", text or "")
    starts = [c.strip().split()[0].lower() for c in clauses if len(c.split()) >= 3]
    return sum(1 for w in starts if w in _ASK_WORDS) >= 2


def _resolve_doc(user_id: str, doc: str):
    """Match a title or id the model passed to one of the user's documents. Returns (doc_id, error)."""
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()
    with get_neo4j_driver().session() as session:
        docs = [(r["i"], r["t"]) for r in session.run(
            "MATCH (:User {id:$u})-[:UPLOADED]->(d:Document) RETURN d.documentId AS i, d.title AS t", u=user_id)]
    want = norm(doc)
    hits = [i for i, t in docs if i == doc or norm(t) == want] or [i for i, t in docs if want and want in norm(t)]
    if len(hits) == 1:
        return hits[0], None
    names = ", ".join(t for _, t in docs)
    why = "matches more than one document" if hits else "matches no document"
    return None, f"The document '{doc}' {why}. Use one of these titles exactly: {names}"


def _do_retrieve(query: str, config: RunnableConfig, *, expand_via_concepts: bool, doc: str = "", parts: int = 1) -> str:
    """Shared retrieval body. Caller picks expand_via_concepts via tool choice."""
    user_id, doc_id = get_user_context_from_config(config)
    if not user_id:
        return "Error: Unable to identify user. Please ensure you're logged in."
    if doc and not doc_id:
        doc_id, err = _resolve_doc(user_id, doc)
        if err:
            return err

    mode = "concept-aware" if expand_via_concepts else "vanilla"
    print(f"🔍 search ({mode}): query='{query[:60]}...', user={user_id}, doc={doc_id}")

    k, max_chars = 5, 16000
    if dynamic_budget_on():
        n = max(int(parts or 1), 1)
        if get_user_context_from_config(config)[1]:      # a document is attached: one document to read
            if n == 1:
                # a message with several parts blends into one vague query: read wider so every part is in the context
                k, max_chars = (10, 30000) if is_multi_part(query) else (5, 16000)
            else:                                        # one search per part: each reads a little
                k, max_chars = 3, 9000
        else:                                            # general chat: many documents to cover
            total, floor = 24000, 6000
            k = 5 if n == 1 else 3 if n == 2 else 2
            max_chars = 16000 if n == 1 else max(floor, total // n)
    context, sources = retrieve_context_with_sources(
        query_text=query,
        user_id=user_id,
        doc_id=doc_id,
        k=k,
        # 16000 fits ~2 full section-expanded blocks plus provenance headers.
        max_chars=max_chars,
        expand_via_concepts=expand_via_concepts,
    )

    if not context:
        return f"No relevant content found for '{query}' in your documents."

    result = f"Found {len(sources)} relevant passages:\n\n{context}"
    if sources:
        source_info = "\n\nSOURCES_FOR_CITATION: " + json.dumps([
            {
                "page": s.get("page"),
                "page_end": s.get("page_end"),
                "title": s.get("title", ""),
                "doc_id": s.get("doc_id", ""),
                "doc_title": s.get("doc_title", "")
            }
            for s in sources[:5]
        ])
        result += source_info
    return result


# ============================================================
# TOOL: SEARCH DOCUMENTS (factoid / single-concept hybrid RAG)
# ============================================================
@tool
def search_documents(query: str, config: RunnableConfig, doc: str = "", parts: int = 1) -> str:
    """
    Hybrid semantic + keyword search for FACTOID queries — single-concept lookups,
    definitions, "what is X" questions, specific facts.

    USE THIS TOOL FOR:
    - Definitions: "what is goitre?", "define synapse"
    - Single-concept lookups: "when did India become a republic?", "who appointed Durai Kumar?"
    - Specific facts: "what causes phototropism?", "where is the medulla located?"

    DO NOT USE THIS TOOL FOR:
    - Comparison or relationship queries (use `search_documents_concept` instead)
    - Summarization / overview queries (use `list_chapter_contents` instead)

    The retrieval system has NO memory of prior turns. Always pass a SELF-CONTAINED,
    SPECIFIC query:
    - Resolve pronouns/anaphora first. "Tell me more about it" → "tell me more about
      <the actual concept from prior turns>".
    - Re-state the key noun(s) explicitly even if the user used a pronoun.
    - Prefer noun phrases over vague questions.

    Examples (BAD → GOOD):
    - "tell me more"            → "detailed mechanism of synaptic transmission"
    - "what about it?"          → "characteristics of the human nervous system"
    - "how does that work?"     → "how nerve impulses travel across a synapse"

    Args:
        query: A self-contained noun-phrase or focused question (5-20 words ideal).
               Must NOT contain unresolved pronouns ("it", "that", "they", "this").
        doc: Optional. The exact title of ONE of the user's documents (from USER'S DOCUMENTS) to
             search only inside it. Leave empty to search all documents.
        parts: Set by the system. Leave at 1.

    Returns:
        Relevant text passages with page numbers and sources.
    """
    return _do_retrieve(query, config, expand_via_concepts=False, doc=doc, parts=parts)


# ============================================================
# TOOL: SEARCH DOCUMENTS (concept-aware multi-hop RAG)
# ============================================================
@tool
def search_documents_concept(query: str, config: RunnableConfig, doc: str = "", parts: int = 1) -> str:
    """
    Concept-aware multi-hop search. **MUST be used whenever the user query
    contains comparison or relationship language**, including but not limited to:

      "compare X and Y"            "difference between X and Y"
      "X vs Y"                     "how is X different from Y"
      "how does X relate to Y"     "connection between X and Y"
      "X versus Y"                 "X compared with Y"
      "everything about X"         "all aspects of X in this document"
      any query naming 2+ distinct concepts/entities

    Mechanism: traverses the document's concept graph (`TEACHES` edges) to
    surface sibling chunks teaching the same concepts. Vanilla vector search
    often retrieves blocks centered on ONE side of a comparison; this tool
    pulls in blocks centered on BOTH sides plus their related concepts.

    Routing rule of thumb: if the user query contains "compare", "vs",
    "versus", "difference", "different", "relate", "relationship",
    "connection", or names two specific concepts joined by "and"/"or" —
    use THIS tool. Don't fall back to `search_documents` for comparisons.

    DO NOT USE THIS TOOL FOR:
    - Single-concept factoid lookups (use `search_documents` — faster, no
      graph hop). E.g., "what is goitre?", "define synapse".
    - Document summarization (use `list_chapter_contents`).

    Same anti-anaphora rules as `search_documents`: pass self-contained queries,
    resolve pronouns first.

    Args:
        query: A query about ONE concept or one side of a comparison (make one call per side);
               a combined multi-concept query is only for a single document
               (e.g., "voluntary actions vs involuntary actions in the nervous
               system", "compare medulla and reflex arc").
        doc: Optional. The exact title of ONE of the user's documents (from USER'S DOCUMENTS) to
             search only inside it. Leave empty to search all documents.
        parts: Set by the system. Leave at 1.

    Returns:
        Direct vector-match passages PLUS sibling passages teaching the same
        concepts (within the same document only — never cross-document).
    """
    return _do_retrieve(query, config, expand_via_concepts=True, doc=doc, parts=parts)


# ============================================================
# HELPER: EXTRACT DOC_ID FROM QUESTION
# ============================================================
import re

UUID_PATTERN = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.IGNORECASE)

def extract_doc_id_from_question(question: str) -> Optional[str]:
    """Extract a UUID doc_id from the question if present."""
    match = UUID_PATTERN.search(question)
    return match.group(0) if match else None


# ============================================================
# TOOL: QUERY STRUCTURE (Text2Cypher)
# ============================================================
# Mutating or admin clauses, matched as whole words so "CREATE(" or "SET\n"
# can't slip past a substring check. Defence in depth: the query also runs
# in a read transaction.
_FORBIDDEN_CYPHER = re.compile(
    r"\b(create|merge|delete|detach|set|remove|drop|foreach|load\s+csv)\b|\bcall\s+(db|dbms|apoc|gds)\.",
    re.IGNORECASE,
)


@tool
def query_structure(question: str, config: RunnableConfig) -> str:
    """
    Query document structure via Neo4j graph using natural language.

    Use for:
    - Listing chapters and sections
    - Counting topics, definitions, examples
    - Understanding document organization
    - Finding what content types exist

    Examples:
    - "What chapters does this document have?"
    - "List all sections in Chapter 2"
    - "How many definitions are in the document?"
    - "What topics are covered?"

    Args:
        question: Natural language question about structure

    Returns:
        Structured data (lists, counts, hierarchies)
    """
    # Extract user_id and doc_id from config
    user_id, doc_id = get_user_context_from_config(config)

    if not user_id:
        return "Error: Unable to identify user. Please ensure you're logged in."

    # Try to extract doc_id from the question if not already set
    if not doc_id:
        extracted_doc_id = extract_doc_id_from_question(question)
        if extracted_doc_id:
            doc_id = extracted_doc_id
            print(f"📎 Extracted doc_id from question: {doc_id}")

    print(f"🔍 query_structure: question='{question[:50]}...', user={user_id}, doc={doc_id}")

    driver = get_neo4j_driver()

    # Build Cypher generation prompt
    cypher_prompt = f"""Given this Neo4j schema:
{CYPHER_SCHEMA}

Generate a Cypher query to answer: "{question}"

Context:
- user_id: "{user_id}"
- doc_id: "{doc_id or 'any (query all user documents)'}"

Requirements:
- ALWAYS start with: MATCH (u:User {{id: $user_id}})-[:UPLOADED]->(d:Document)
- If doc_id is provided, add: WHERE d.documentId = $doc_id
- Use DISTINCT to avoid duplicates
- Return meaningful column names
- Limit results to 50 max
- CRITICAL: When using RETURN DISTINCT, only ORDER BY columns that appear in the RETURN clause
- Keep queries simple - use Chapter/Section nodes for structure, not ContentBlock

Return ONLY the Cypher query, no explanation or markdown."""

    try:
        # Generate Cypher
        response = cypher_llm.invoke(cypher_prompt)
        cypher = response.content.strip()

        # Clean up any markdown formatting
        if cypher.startswith("```"):
            cypher = cypher.split("```")[1]
            if cypher.startswith("cypher"):
                cypher = cypher[6:]
            cypher = cypher.strip()

        print(f"🔍 Text2Cypher generated:\n{cypher}")

        # SECURITY: validate the generated Cypher before executing.
        # The LLM is *told* to scope by `MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)`,
        # but a hostile user message could prompt-inject a query without that scope or with
        # a write clause. We enforce both invariants here as code, not prompt:
        # (1) must contain the user-scoped MATCH, and
        # (2) must not contain mutating clauses.
        cypher_lower = cypher.lower()
        is_user_scoped = (
            "match (u:user {id: $user_id})-[:uploaded]->(d:document)" in cypher_lower.replace("\n", " ").replace("  ", " ")
            or '$user_id' in cypher_lower and ":user" in cypher_lower and ":uploaded" in cypher_lower
        )
        has_forbidden = bool(_FORBIDDEN_CYPHER.search(cypher))

        if has_forbidden or not is_user_scoped:
            print(f"⛔ rejected unsafe cypher (scoped={is_user_scoped}, forbidden={has_forbidden})")
            return fallback_structure_query(user_id, doc_id, error_context="cypher rejected by safety gate")

        # Execute in a READ transaction: Neo4j rejects any write server-side,
        # whatever slipped past the token check above.
        with driver.session() as session:
            # Always pass doc_id (even if None) since LLM may reference it
            params = {"user_id": user_id, "doc_id": doc_id}

            records = session.execute_read(
                lambda tx: [dict(r) for r in tx.run(cypher, **params)]
            )

        if not records:
            return f"No results found for: {question}"

        # Format results
        return format_cypher_results(question, records)

    except Exception as e:
        print(f"❌ Text2Cypher error: {e}")
        # Fallback to simple structure query - return with error context
        # so the agent knows the query failed and can try alternatives
        return fallback_structure_query(user_id, doc_id, error_context=str(e))


def format_cypher_results(question: str, records: List[dict]) -> str:
    """Format Cypher query results into readable text."""
    if not records:
        return "No results found."

    # If single column, format as list
    if len(records[0]) == 1:
        key = list(records[0].keys())[0]
        items = [str(r[key]) for r in records if r[key]]
        return f"Found {len(items)} results:\n" + "\n".join(f"- {item}" for item in items)

    # If count query
    if len(records) == 1 and any(k.lower().startswith('count') for k in records[0].keys()):
        counts = [f"{k}: {v}" for k, v in records[0].items()]
        return "\n".join(counts)

    # Multi-column: format as structured list
    result_lines = []
    for r in records[:30]:  # Limit display
        parts = [f"{k}: {v}" for k, v in r.items() if v is not None]
        result_lines.append("• " + ", ".join(parts))

    return f"Found {len(records)} results:\n" + "\n".join(result_lines)


def fallback_structure_query(user_id: str, doc_id: Optional[str] = None, error_context: Optional[str] = None) -> str:
    """Fallback when Text2Cypher fails - return basic structure with context."""
    driver = get_neo4j_driver()

    try:
        with driver.session() as session:
            if doc_id:
                # Query for specific document structure
                result = session.run("""
                    MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document {documentId: $doc_id})
                    OPTIONAL MATCH (d)-[:HAS_CHAPTER]->(c:Chapter)
                    OPTIONAL MATCH (d)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
                    WITH d,
                         collect(DISTINCT c.title) AS chapters,
                         collect(DISTINCT cb.chapter_title) AS content_chapters,
                         count(DISTINCT cb) AS block_count
                    RETURN d.title AS document,
                           d.documentId AS doc_id,
                           chapters,
                           content_chapters,
                           block_count
                """, user_id=user_id, doc_id=doc_id)
            else:
                # Query all documents
                result = session.run("""
                    MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)
                    OPTIONAL MATCH (d)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
                    WITH d, count(DISTINCT cb) AS block_count
                    RETURN d.title AS document,
                           d.documentId AS doc_id,
                           block_count
                    ORDER BY d.title
                """, user_id=user_id)

            records = [dict(r) for r in result]

            if not records:
                return "No documents found for this user."

            # Format results with helpful context
            formatted = format_cypher_results("Document structure", records)

            # If we had an error, add context so agent knows this is a fallback
            if error_context:
                # Don't include raw error - just indicate we used fallback
                formatted = f"[Using basic structure query]\n\n{formatted}"

            return formatted

    except Exception as e:
        print(f"❌ Fallback query also failed: {e}")
        # Return a clear message that prevents retry loops
        return "Unable to query document structure. Please try using search_documents tool instead to find content."


# ============================================================
# TOOL: GET QUESTIONS
# ============================================================
@tool
def get_questions(
    config: RunnableConfig,
    chapter: Optional[str] = None,
    difficulty: Optional[str] = None,
    question_type: Optional[str] = None,
    count: int = 1
) -> str:
    """
    Retrieve generated practice questions from the database.

    Use for:
    - "Give me a question"
    - "Quiz me on chapter 2"
    - "Show me some practice problems"
    - "Test my understanding of thermodynamics"

    Args:
        chapter: Optional - filter by chapter title
        difficulty: Optional - "basic", "intermediate", or "advanced"
        question_type: Optional - "multiple_choice", "short_answer", or "long_answer"
        count: Number of questions to return (default 1)

    Returns:
        Formatted question(s) with options/key points.
    """
    # Extract user_id and doc_id from config
    user_id, doc_id = get_user_context_from_config(config)

    if not user_id:
        return "Error: Unable to identify user. Please ensure you're logged in."

    print(f"🔍 get_questions: chapter={chapter}, difficulty={difficulty}, user={user_id}, doc={doc_id}")

    driver = get_neo4j_driver()

    # Build query based on filters
    query = """
    MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)
    """

    if doc_id:
        query += "WHERE d.documentId = $doc_id\n"

    query += """
    MATCH (d)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
    MATCH (q:Question {block_id: cb.block_id, doc_id: d.documentId})
    """

    if chapter:
        query += "WHERE cb.chapter_title CONTAINS $chapter\n"

    query += """
    RETURN q.question_id AS question_id, q.text AS text, q.bloom_level AS bloom_level,
           q.difficulty AS difficulty, q.question_type AS question_type,
           q.options AS options, q.correct_answer AS correct_answer,
           q.key_points AS key_points, q.expected_time AS expected_time,
           d.title AS doc_title, cb.chapter_title AS chapter
    LIMIT 120
    """

    try:
        with driver.session() as session:
            params = {"user_id": user_id}
            if doc_id:
                params["doc_id"] = doc_id
            if chapter:
                params["chapter"] = chapter

            result = session.run(query, **params)
            records = [dict(r) for r in result]

        if not records:
            return "No practice questions found. Questions are generated during document ingestion."

        all_questions = []
        for r in records:
            r["_source_chapter"] = r.get("chapter") or "Unknown"
            r["_source_doc"] = r.get("doc_title") or "Document"
            all_questions.append(r)

        if not all_questions:
            return "No questions available in the database."

        # Filter by difficulty if specified
        if difficulty:
            filtered = [q for q in all_questions if q.get("difficulty", "").lower() == difficulty.lower()]
            if filtered:
                all_questions = filtered

        # Filter by question type if specified
        if question_type:
            filtered = [q for q in all_questions if q.get("question_type", "").lower() == question_type.lower()]
            if filtered:
                all_questions = filtered

        # Select random questions
        selected = random.sample(all_questions, min(count, len(all_questions)))

        # Format questions
        return format_questions(selected)

    except Exception as e:
        print(f"❌ get_questions error: {e}")
        return f"Error retrieving questions: {str(e)}"


def format_questions(questions: List[dict]) -> str:
    """Format questions for display."""
    if not questions:
        return "No questions to display."

    formatted = []
    for i, q in enumerate(questions, 1):
        text = q.get("text", "No question text")
        q_type = q.get("question_type", "unknown")
        difficulty = q.get("difficulty", "unknown")
        chapter = q.get("_source_chapter", "")

        parts = [f"**Question {i}** ({difficulty}, {q_type})"]
        if chapter:
            parts[0] += f" - {chapter}"
        parts.append(f"\n{text}")

        # Add options for MCQ
        if q_type == "multiple_choice" and q.get("options"):
            parts.append("\nOptions:")
            for j, opt in enumerate(q["options"]):
                letter = chr(65 + j)  # A, B, C, D
                parts.append(f"  {letter}. {opt}")

        # Add key points for long answer
        if q_type == "long_answer" and q.get("key_points"):
            parts.append("\nKey points to cover:")
            for kp in q["key_points"][:3]:
                parts.append(f"  • {kp}")

        formatted.append("\n".join(parts))

    return "\n\n---\n\n".join(formatted)


# ============================================================
# TOOL: GET RULES (Dynamic Context)
# ============================================================
@tool
def get_rules(topics: List[str], config: RunnableConfig) -> str:
    """
    Retrieve formatting and behavior rules for specific topics.

    Call this BEFORE responding when you need guidance on:
    - "math" - How to format equations and mathematical expressions
    - "sources" - How to cite document sources properly
    - "style" - Response tone and structure guidelines
    - "tools" - When to use which tool

    Args:
        topics: List of rule topics needed (e.g., ["math", "sources"])

    Returns:
        Relevant rules for the requested topics.

    Example usage:
    - User asks about physics equation → get_rules(["math", "sources"])
    - User asks for explanation → get_rules(["style", "sources"])
    - Unsure which tool → get_rules(["tools"])
    """
    rules_dir = Path(__file__).parent / "rules"

    topic_to_file = {
        "math": "math_formatting.md",
        "sources": "source_citation.md",
        "style": "response_style.md",
        "tools": "tool_selection.md",
    }

    result = []
    for topic in topics:
        topic_lower = topic.lower().strip()
        if topic_lower in topic_to_file:
            file_path = rules_dir / topic_to_file[topic_lower]
            if file_path.exists():
                content = file_path.read_text()
                result.append(f"## Rules for: {topic_lower}\n\n{content}")
                print(f"📋 Loaded rules: {topic_lower}")

    if result:
        return "\n\n---\n\n".join(result)

    available = ", ".join(topic_to_file.keys())
    return f"No rules found for: {topics}. Available topics: {available}"


# ============================================================
# TOOL: LIST CHAPTER CONTENTS (structural enumeration)
# ============================================================
@tool
def list_chapter_contents(config: RunnableConfig, chapter: Optional[str] = None) -> str:
    """
    Enumerate the document's structure (chapters → sections) for SUMMARIZATION /
    OVERVIEW queries. No vector search — pure Cypher traversal of the hierarchy.

    USE THIS TOOL FOR:
    - "Summarize this chapter" / "give me an overview of the document"
    - "What's covered in this document?"
    - "List all sections" / "what topics are in this PDF?"
    - "Walk me through what we'll learn"

    DO NOT USE THIS TOOL FOR:
    - Specific factual questions (use `search_documents`)
    - Comparing concepts (use `search_documents_concept`)

    Returns a structured outline. The agent should then summarize from the outline
    or call `search_documents` per section if deeper detail is needed.

    Args:
        chapter: Optional — filter to one chapter's sections. If omitted, returns
                 all chapters and sections in the document.

    Returns:
        Markdown outline of the document's hierarchy.
    """
    user_id, doc_id = get_user_context_from_config(config)
    if not user_id:
        return "Error: Unable to identify user. Please ensure you're logged in."

    print(f"📋 list_chapter_contents: chapter={chapter!r}, user={user_id}, doc={doc_id}")

    driver = get_neo4j_driver()
    try:
        with driver.session() as session:
            if chapter:
                cypher = """
                    MATCH (u:User {id: $uid})-[:UPLOADED]->(d:Document)-[:HAS_CHAPTER]->(c:Chapter)
                    WHERE ($doc = '' OR d.documentId = $doc) AND c.title CONTAINS $chap
                    OPTIONAL MATCH (c)-[:HAS_SECTION]->(s:Section)
                    RETURN c.title AS chapter, collect(DISTINCT s.title) AS sections,
                           d.title AS doc_title, d.documentId AS doc_id
                    ORDER BY c.title
                """
                result = session.run(cypher, uid=user_id, doc=doc_id or "", chap=chapter)
            else:
                cypher = """
                    MATCH (u:User {id: $uid})-[:UPLOADED]->(d:Document)-[:HAS_CHAPTER]->(c:Chapter)
                    WHERE $doc = '' OR d.documentId = $doc
                    OPTIONAL MATCH (c)-[:HAS_SECTION]->(s:Section)
                    RETURN c.title AS chapter, collect(DISTINCT s.title) AS sections,
                           d.title AS doc_title, d.documentId AS doc_id
                    ORDER BY c.title
                """
                result = session.run(cypher, uid=user_id, doc=doc_id or "")
            rows = [dict(r) for r in result]
    except Exception as e:
        return f"Error listing chapter contents: {e}"

    if not rows:
        return "No chapters found in this document."

    lines = [f"**Document outline:** {rows[0].get('doc_title', 'Document')}", ""]
    for row in rows:
        lines.append(f"### {row['chapter']}")
        for sec in (row.get("sections") or []):
            if sec:
                lines.append(f"- {sec}")
        lines.append("")
    return "\n".join(lines)


# ============================================================
# EXPORT ALL TOOLS
# ============================================================
knowledge_tools = [
    search_documents,            # factoid / single-concept lookups
    search_documents_concept,    # comparison / multi-hop / relationship queries
    list_chapter_contents,       # structural enumeration for summarization
    query_structure,             # text2cypher for arbitrary structure queries
    get_questions,
    get_rules,
]
