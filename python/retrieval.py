"""
Hybrid Search retrieval for chat agent.
Uses Neo4j vector indexes + Fulltext indexes with Reciprocal Rank Fusion (RRF).
Supports user-scoped retrieval for document isolation.

Optional Cohere reranking on top-K candidates is gated behind RAG_RERANK_ENABLED.
"""

import os
from concurrent.futures import ThreadPoolExecutor
import re
import time
import logging
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv
from ingestion_workflow import embed_text, get_neo4j_driver, reset_neo4j_driver

load_dotenv()

logger = logging.getLogger(__name__)

# Conditional phase-timing for RAG pipeline. Off by default. Set RAG_TIMING=1
# to print per-phase ms breakdowns to stderr — useful for hunting slow steps.
_RAG_TIMING = os.getenv("RAG_TIMING") == "1"


def _phase_timer():
    """Return (mark_fn, summary_fn). mark_fn(name) records a phase time;
    summary_fn() prints the breakdown if RAG_TIMING is on."""
    t0 = time.time()
    last = t0
    phases: list[tuple[str, float]] = []

    def mark(name: str) -> None:
        nonlocal last
        now = time.time()
        phases.append((name, (now - last) * 1000))
        last = now

    def summary(label: str = "retrieval") -> None:
        if not _RAG_TIMING:
            return
        total_ms = (time.time() - t0) * 1000
        parts = "  ".join(f"{n}={int(ms)}ms" for n, ms in phases)
        print(f"⏱️  {label}: total={int(total_ms)}ms  {parts}")

    return mark, summary


# ---- Optional reranker -------------------------------------------------------

_COHERE_CLIENT = None  # Module-level so we don't pay TLS handshake per call.
_COHERE_DOC_CHARS = 1500  # Trim long combined_context — rerank quality plateaus quickly.


def _get_cohere_client():
    global _COHERE_CLIENT
    if _COHERE_CLIENT is not None:
        return _COHERE_CLIENT
    api_key = os.getenv("COHERE_API_KEY")
    if not api_key:
        return None
    import cohere
    _COHERE_CLIENT = cohere.ClientV2(api_key=api_key)
    return _COHERE_CLIENT


def _rerank_candidates(query: str, items: List[Dict[str, Any]], top_n: int = 8) -> List[Dict[str, Any]]:
    """Re-score RRF candidates using Cohere Rerank v3.5.

    Returns top_n items in the new order. Falls back to the original RRF order
    if rerank is disabled, the API key is missing, or the API call fails — so
    callers can wire this in without changing their error handling.

    On 429 (free-tier rate limit) we retry with exponential backoff up to
    RAG_RERANK_MAX_RETRIES (default 3). Total wait is bounded so we don't hang
    the chat path; we'd rather degrade to RRF order than block on Cohere.

    Gated by env var RAG_RERANK_ENABLED (default off). Requires COHERE_API_KEY.
    """
    import time as _time

    if not items:
        return items
    if os.getenv("RAG_RERANK_ENABLED", "0") != "1":
        return items[:top_n]

    co = _get_cohere_client()
    if co is None:
        logger.warning("RAG_RERANK_ENABLED=1 but COHERE_API_KEY is not set; skipping rerank")
        return items[:top_n]

    docs: List[str] = []
    for it in items:
        node = it.get("node") or {}
        text = node.get("combined_context") or node.get("text_content") or ""
        docs.append(text[:_COHERE_DOC_CHARS])

    max_retries = int(os.getenv("RAG_RERANK_MAX_RETRIES", "3"))
    for attempt in range(max_retries + 1):
        try:
            res = co.rerank(
                model="rerank-v3.5",
                query=query,
                documents=docs,
                top_n=min(top_n, len(docs)),
            )
            reordered = []
            for r in res.results:
                picked = items[r.index]
                picked = {**picked, "rerank_score": getattr(r, "relevance_score", None)}
                reordered.append(picked)
            return reordered
        except Exception as e:
            status = getattr(e, "status_code", None)
            is_429 = status == 429 or "TooManyRequests" in type(e).__name__
            if is_429 and attempt < max_retries:
                # Free tier is ~10 RPM → wait ~7s on first 429, then 14s, then 21s
                wait_s = 7 * (attempt + 1)
                logger.info(f"Cohere 429 — backoff {wait_s}s (attempt {attempt+1}/{max_retries})")
                _time.sleep(wait_s)
                continue
            logger.warning(f"Cohere rerank failed (status={status}); falling back to RRF order: {type(e).__name__}")
            return items[:top_n]
    return items[:top_n]

# USER-FILTERED HYBRID SEARCH QUERY (Vector + Keyword + RRF Fusion)
# Pre-fetches user's ContentBlocks, then runs vector/keyword search within that set
# Supports optional doc_id for single-document scoping
# Now also filters by min_vector_score to exclude semantically distant results
RETRIEVAL_QUERY = """
// Step 1: Get ContentBlocks owned by this user (optionally filtered to single doc)
MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
WHERE $doc_id = '' OR d.documentId = $doc_id
WITH collect(cb) AS userBlocks, collect(id(cb)) AS userBlockIds, $qvec AS qvec, $query_text AS qt, $min_vector_score AS minVecScore

// Step 2: Vector Search (returns top candidates from ENTIRE index)
CALL db.index.vector.queryNodes($index_name, $limit * 3, qvec)
YIELD node, score AS vectorScore
// Filter to only user's blocks AND filter by min vector similarity
WHERE id(node) IN userBlockIds AND vectorScore >= minVecScore
WITH userBlocks, userBlockIds, qt, collect({node: node, score: vectorScore}) AS vectorResults

// Step 3: Keyword Search
CALL db.index.fulltext.queryNodes('contentBlockFulltextIdx', qt, {limit: $limit * 3})
YIELD node, score AS keywordScore
// Filter to only user's blocks
WHERE id(node) IN userBlockIds
WITH vectorResults, collect({node: node, score: keywordScore}) AS keywordResults

// Step 4: Prepare ranked lists for RRF
WITH [r IN vectorResults | r.node] AS vectorNodes,
     [r IN keywordResults | r.node] AS keywordNodes

// Step 5: RRF Fusion - combine all unique candidates
UNWIND (vectorNodes + keywordNodes) AS candidate
WITH DISTINCT candidate, vectorNodes, keywordNodes

// Calculate 0-based Rank in each list (or null if not found)
WITH candidate, 
     [x IN range(0, size(vectorNodes)-1) WHERE vectorNodes[x] = candidate][0] AS vRank,
     [x IN range(0, size(keywordNodes)-1) WHERE keywordNodes[x] = candidate][0] AS kRank

// Apply RRF Formula: Score = 1 / (60 + rank + 1)
WITH candidate,
     CASE WHEN vRank IS NOT NULL THEN 1.0 / (60 + vRank + 1) ELSE 0.0 END AS vScore,
     CASE WHEN kRank IS NOT NULL THEN 1.0 / (60 + kRank + 1) ELSE 0.0 END AS kScore

// Step 6: Traverse to parent Document to get doc_id and title
MATCH (d:Document)-[:HAS_CONTENT_BLOCK]->(candidate)

RETURN candidate, (vScore + kScore) AS score, d.documentId AS doc_id, d.title AS doc_title
ORDER BY score DESC
LIMIT $limit
"""

# Fallback query without user filtering (for backwards compatibility / testing)
# Also filters by min_vector_score to exclude semantically distant results
RETRIEVAL_QUERY_NO_USER = """
// 1. Vector Search (Semantic) - filter by min similarity
CALL db.index.vector.queryNodes($index_name, $limit * 2, $qvec)
YIELD node, score
WHERE score >= $min_vector_score
WITH collect(node) AS vectorNodes, $query_text AS qt

// 2. Keyword Search (Exact Match)
CALL db.index.fulltext.queryNodes('contentBlockFulltextIdx', qt, {limit: $limit})
YIELD node, score
WITH vectorNodes, collect(node) AS keywordNodes

// 3. RRF Fusion Calculation
UNWIND (vectorNodes + keywordNodes) AS candidate
WITH DISTINCT candidate, vectorNodes, keywordNodes

WITH candidate,
     [x IN range(0, size(vectorNodes)-1) WHERE vectorNodes[x] = candidate][0] AS vRank,
     [x IN range(0, size(keywordNodes)-1) WHERE keywordNodes[x] = candidate][0] AS kRank

WITH candidate,
     CASE WHEN vRank IS NOT NULL THEN 1.0 / (60 + vRank + 1) ELSE 0.0 END AS vScore,
     CASE WHEN kRank IS NOT NULL THEN 1.0 / (60 + kRank + 1) ELSE 0.0 END AS kScore

// Traverse to parent Document to get doc_id and title
MATCH (d:Document)-[:HAS_CONTENT_BLOCK]->(candidate)

RETURN candidate, (vScore + kScore) AS score, d.documentId AS doc_id, d.title AS doc_title
ORDER BY score DESC
LIMIT $limit
"""

# USER-SCOPED HYBRID SEARCH (used by retrieve_context_with_sources)
#
# Two independent legs, each ranked INSIDE the user's own blocks, fused with
# Reciprocal Rank Fusion in Python:
#   vector  - exact cosine similarity over the user's blocks. The old code asked the
#             global vector index for its top 15 and filtered to the user afterwards,
#             so other people's / system content (CLAT passages) could crowd the user's
#             documents out of the candidate list entirely.
#   keyword - Lucene fulltext, over-fetched (the index is global, it cannot be scoped)
#             and then scoped to the user's blocks, with the question sanitised first.
# A leg that finds nothing no longer empties the whole result (the old single Cypher
# query returned zero rows when either leg was empty). See docs/decisions/0020.
def dynamic_budget_on() -> bool:
    """How much to read per search follows the question (CHAT_DYNAMIC_BUDGET, default on; read per call so a test can switch it)."""
    return os.getenv("CHAT_DYNAMIC_BUDGET", "1") == "1"


RRF_K = 60                # RRF constant: score = 1 / (RRF_K + rank + 1)
CANDIDATE_DEPTH_FACTOR = 3  # each leg keeps limit * 3 candidates before fusion
# Minimum fused RRF score. A block found by only one leg scores at most 1/61 = 0.0164,
# so the old default of 0.018 silently dropped every single-leg hit. 0.0 keeps them all.
DEFAULT_MIN_RRF_SCORE = 0.0
KEYWORD_OVERFETCH = 200   # global fulltext hits fetched before scoping to the user

_SCOPE_MATCH = """
MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)-[:HAS_CONTENT_BLOCK]->(cb:ContentBlock)
WHERE ($doc_id = '' OR d.documentId = $doc_id)
  AND ($chapter = '' OR cb.chapter_title = $chapter)
  AND ($section = '' OR cb.section_title = $section)
  AND ($content_type = '' OR cb.content_type = $content_type)
"""

VECTOR_LEG_QUERY = _SCOPE_MATCH + """
WITH cb, d, vector.similarity.cosine(cb.embedding, $qvec) AS leg_score
WHERE leg_score >= $min_vector_score
RETURN cb {.*, embedding: null} AS node, d.documentId AS doc_id, d.title AS doc_title, leg_score
ORDER BY leg_score DESC
LIMIT $depth
"""

KEYWORD_LEG_QUERY = """
CALL db.index.fulltext.queryNodes('contentBlockFulltextIdx', $kw_query, {limit: $overfetch})
YIELD node AS cb, score AS leg_score
MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)-[:HAS_CONTENT_BLOCK]->(cb)
WHERE ($doc_id = '' OR d.documentId = $doc_id)
  AND ($chapter = '' OR cb.chapter_title = $chapter)
  AND ($section = '' OR cb.section_title = $section)
  AND ($content_type = '' OR cb.content_type = $content_type)
RETURN cb {.*, embedding: null} AS node, d.documentId AS doc_id, d.title AS doc_title, leg_score
ORDER BY leg_score DESC
LIMIT $depth
"""

# Characters with meaning in Lucene query syntax. A raw question such as "V/I ratio",
# "page 3/4" or "resistance [ohm]" is a syntax error and crashed the old keyword leg.
_LUCENE_SPECIALS = re.compile(r'[+\-&|!(){}\[\]^"~*?:\\/]')
_LUCENE_OPERATORS = re.compile(r"\b(AND|OR|NOT)\b")


def sanitize_keyword_query(text: str) -> str:
    """Turn free text into a safe Lucene query: an OR of its words.

    Special characters become spaces and the boolean operators AND/OR/NOT are
    lower-cased so they are searched as words instead of being parsed.
    """
    text = _LUCENE_SPECIALS.sub(" ", text or "")
    text = _LUCENE_OPERATORS.sub(lambda m: m.group(1).lower(), text)
    return " ".join(text.split())


def _rows_to_hits(rows) -> List[Dict[str, Any]]:
    hits = []
    for r in rows:
        node = {k: v for k, v in dict(r["node"]).items() if v is not None}
        hits.append({
            "node": node,
            "doc_id": r["doc_id"],
            "doc_title": r["doc_title"] or "Document",
        })
    return hits


def fuse_rrf(vector_hits: List[Dict[str, Any]], keyword_hits: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Reciprocal Rank Fusion of two ranked hit lists (best first).

    A block's score is the sum of 1 / (RRF_K + rank + 1) over the lists it appears
    in (rank is 0-based). Blocks found by only one leg are kept. Returns hits sorted
    by fused score, best first; ties keep vector-leg order.
    """
    fused: Dict[str, Dict[str, Any]] = {}
    for leg in (vector_hits, keyword_hits):
        for rank, hit in enumerate(leg):
            key = hit["node"].get("block_id") or id(hit)
            entry = fused.setdefault(key, {**hit, "score": 0.0})
            entry["score"] += 1.0 / (RRF_K + rank + 1)
    return sorted(fused.values(), key=lambda h: -h["score"])


_LEG_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="retrieval-leg")   # shared; sessions are per call


def _search_user_blocks(
    driver,
    query_text: str,
    qvec: List[float],
    *,
    user_id: str,
    doc_id: Optional[str],
    chapter: Optional[str],
    section: Optional[str],
    content_type: Optional[str],
    limit: int,
    min_vector_score: float,
) -> List[Dict[str, Any]]:
    """Run both legs inside the user's blocks and return the fused top `limit` hits."""
    scope = {
        "user_id": user_id,
        "doc_id": doc_id or "",
        "chapter": chapter or "",
        "section": section or "",
        "content_type": content_type or "",
    }
    depth = limit * CANDIDATE_DEPTH_FACTOR

    def vector_leg() -> List[Dict[str, Any]]:
        with driver.session() as session:
            return _rows_to_hits(session.run(
                VECTOR_LEG_QUERY, qvec=qvec, min_vector_score=min_vector_score, depth=depth, **scope
            ))

    def keyword_leg() -> List[Dict[str, Any]]:
        kw_query = sanitize_keyword_query(query_text)
        if not kw_query:
            return []
        try:
            with driver.session() as session:
                return _rows_to_hits(session.run(
                    KEYWORD_LEG_QUERY, kw_query=kw_query, overfetch=KEYWORD_OVERFETCH, depth=depth, **scope
                ))
        except Exception as e:  # degrade to vector-only rather than fail the whole search
            print(f"⚠️ Keyword leg failed (continuing with vector only): {e}")
            return []

    # The two legs are independent queries and each costs a network round trip to the database (about 0.1 to 0.5 s
    # to Aura from here), so they run side by side instead of one after the other. One session per thread.
    # Off by default (RETRIEVAL_PARALLEL_LEGS=1 turns it on): the first test of running them side by side was slower.
    if os.getenv("RETRIEVAL_PARALLEL_LEGS", "0") == "1":
        keyword_future = _LEG_POOL.submit(keyword_leg)
        vector_hits = vector_leg()
        keyword_hits = keyword_future.result()
    else:
        vector_hits = vector_leg()
        keyword_hits = keyword_leg()
    return fuse_rrf(vector_hits, keyword_hits)[:limit]


def retrieve_context_with_sources(
    query_text: str,
    user_id: str = None,
    doc_id: str = None,
    chapter: str = None,
    section: str = None,
    content_type: str = None,
    index_name: str = "contentBlockEmbeddingIdx",
    k: int = 8,
    min_score: float = DEFAULT_MIN_RRF_SCORE,
    min_vector_score: float = 0.60,
    max_chars: int = 12000,
    expand_via_concepts: bool = False,
    concept_expansion_limit: int = 4,
) -> tuple[str, List[Dict[str, Any]]]:
    """
    Retrieve context with optional hierarchy filtering and return both formatted context and sources.

    Args:
        query_text: User query string
        user_id: User ID for document isolation
        doc_id: Optional document ID to scope to single document
        chapter: Optional chapter title to scope retrieval
        section: Optional section title to scope retrieval
        content_type: Optional content type filter (definition, example, theorem, etc.)
        index_name: Name of Neo4j vector index
        k: Number of candidate results
        min_score: Minimum fused RRF score (default 0.0 = keep everything the legs found)
        min_vector_score: Minimum vector similarity (cosine, 0-1 scale as the index reports it)
        max_chars: Character budget for context

    Returns:
        Tuple of (context_string, sources_list)
        sources_list contains dicts with: page, title, excerpt, doc_id, chapter, section, content_type
    """
    mark, _summary = _phase_timer()
    driver = get_neo4j_driver()
    mark("driver")
    qvec = embed_text(query_text)
    mark("embed")

    if not qvec:
        return "", []

    try:
        if user_id:
            items = _search_user_blocks(
                driver, query_text, qvec,
                user_id=user_id, doc_id=doc_id, chapter=chapter, section=section,
                content_type=content_type, limit=k, min_vector_score=min_vector_score,
            )
        else:
            # Global testing mode (no user): original single-query path
            with driver.session() as session:
                result = session.run(
                    RETRIEVAL_QUERY_NO_USER,
                    qvec=qvec, query_text=query_text, index_name=index_name,
                    limit=k, min_vector_score=min_vector_score,
                )
                items = [
                    {
                        "node": dict(record["candidate"]),
                        "score": record["score"],
                        "doc_id": record.get("doc_id"),
                        "doc_title": record.get("doc_title") or "Document",
                    }
                    for record in result
                ]
        items = [item for item in items if item["score"] >= min_score]
    except Exception as e:
        print(f"❌ Neo4j query failed: {e}")
        reset_neo4j_driver()   # a dead or moved connection: the next search reconnects instead of reusing it
        return "", []
    mark("vector+fulltext+RRF")

    # Optional rerank step (gated by RAG_RERANK_ENABLED env). Reorders/truncates
    # to top-k BEFORE section expansion so we expand around the best chunks
    # rather than wasting expansion quota on low-quality candidates.
    items = _rerank_candidates(query_text, items, top_n=k)
    mark("rerank")

    # Optional concept-expansion (GraphRAG-lite): for each top retrieved block,
    # find concepts it teaches, then surface OTHER blocks teaching those same
    # concepts within the same doc. Fills in topical siblings the vector search
    # missed (e.g., query "voluntary actions" hits one block, but the concept
    # "Voluntary Action" is also taught in 2 other blocks — those get pulled
    # in here). Scoped to within-doc only — never cross-doc for user uploads.
    if expand_via_concepts and items:
        try:
            existing_block_ids = {it["node"].get("block_id") for it in items}
            top_block_ids = [it["node"].get("block_id") for it in items[:3] if it["node"].get("block_id")]
            if top_block_ids:
                with driver.session() as concept_session:
                    expansion = concept_session.run(
                        """
                        // Find concepts taught by top retrieval hits
                        MATCH (top:ContentBlock)-[:TEACHES]->(c:Concept)
                        WHERE top.block_id IN $top_block_ids
                        WITH collect(DISTINCT c) AS concepts, $existing_ids AS existing
                        UNWIND concepts AS concept
                        // Find sibling blocks teaching the same concept (same user/doc scope)
                        MATCH (sibling:ContentBlock)-[:TEACHES]->(concept)
                        WHERE NOT sibling.block_id IN existing
                        // Restrict to same document(s) the top hits came from
                        MATCH (d:Document)-[:HAS_CONTENT_BLOCK]->(sibling)
                        WHERE d.documentId IN $sibling_doc_ids
                        WITH sibling, d, count(DISTINCT concept) AS shared_concepts
                        ORDER BY shared_concepts DESC
                        RETURN sibling, d.documentId AS doc_id, d.title AS doc_title, shared_concepts
                        LIMIT $limit
                        """,
                        top_block_ids=top_block_ids,
                        existing_ids=list(existing_block_ids),
                        sibling_doc_ids=list({it.get("doc_id") for it in items[:3] if it.get("doc_id")}),
                        limit=concept_expansion_limit,
                    )
                    for record in expansion:
                        # Score expanded items as 0.6× the median RRF score so they
                        # rank below direct hits but above section siblings.
                        median_score = items[len(items) // 2]["score"] if items else 0.02
                        items.append({
                            "node": dict(record["sibling"]),
                            "score": median_score * 0.6,
                            "doc_id": record["doc_id"],
                            "doc_title": record["doc_title"] or "Document",
                            "expansion_source": "concept",
                            "shared_concepts": record["shared_concepts"],
                        })
                    print(f"🧠 Concept-expansion added {len(items) - len(existing_block_ids)} blocks")
        except Exception as e:
            print(f"⚠️ Concept expansion failed (non-fatal): {e}")
    mark("concept-expand")

    # Expand matched chunks to include section siblings for richer context
    # Group matched items by (doc_id, section_title) so we fetch each section once
    section_context_cache = {}  # (doc_id, section_title) -> combined sibling text
    for item in items:
        node = item["node"]
        section_title = node.get("section_title")
        item_doc_id = item.get("doc_id")
        if section_title and item_doc_id:
            key = (item_doc_id, section_title)
            if key not in section_context_cache:
                section_context_cache[key] = None  # Placeholder, fetch below

    if section_context_cache and os.getenv("RETRIEVAL_SIBLINGS_ONE_QUERY", "0") != "1":
        # The original: one query per matched section, in one session.
        try:
            with driver.session() as sibling_session:
                for (sid_doc, sid_section) in list(section_context_cache.keys()):
                    result = sibling_session.run("""
                        MATCH (s:Section {doc_id: $doc_id, title: $section_title})-[:CONTAINS]->(cb:ContentBlock)
                        RETURN cb.text_content AS text, cb.chunk_index AS idx
                        ORDER BY cb.chunk_index
                    """, doc_id=sid_doc, section_title=sid_section)
                    sibling_texts = [r["text"] for r in result if r.get("text")]
                    if len(sibling_texts) > 1:
                        section_context_cache[(sid_doc, sid_section)] = "\n\n".join(sibling_texts)
        except Exception as e:
            print(f"⚠️ Section sibling expansion failed (non-fatal): {e}")
    elif section_context_cache:
        try:
            # One query for every matched section (RETRIEVAL_SIBLINGS_ONE_QUERY=1; under test).
            pairs = [{"doc_id": d, "title": t} for (d, t) in section_context_cache]
            with driver.session() as sibling_session:
                rows = sibling_session.run("""
                    UNWIND $pairs AS p
                    MATCH (s:Section {doc_id: p.doc_id, title: p.title})-[:CONTAINS]->(cb:ContentBlock)
                    RETURN p.doc_id AS doc_id, p.title AS title, cb.text_content AS text, cb.chunk_index AS idx
                    ORDER BY doc_id, title, idx
                """, pairs=pairs)
                grouped: Dict[tuple, List[str]] = {}
                for r in rows:
                    if r.get("text"):
                        grouped.setdefault((r["doc_id"], r["title"]), []).append(r["text"])
            for key, texts in grouped.items():
                if len(texts) > 1:
                    section_context_cache[key] = "\n\n".join(texts)
        except Exception as e:
            print(f"⚠️ Section sibling expansion failed (non-fatal): {e}")
    mark("section-expand")

    seen_block_ids = set()
    seen_sections = set()  # Track sections already included (for dedup)
    context_parts = []
    sources = []
    total_chars = 0

    for item in items:
        node = item["node"]
        block_id = node.get("block_id", "unknown")

        if block_id in seen_block_ids:
            continue
        seen_block_ids.add(block_id)

        # Extract page info and document info (from graph traversal)
        page_start = node.get("page_start") or node.get("page_number") or node.get("page_from")
        page_end = node.get("page_end") or page_start
        doc_id_val = item.get("doc_id") or "?"
        doc_title_val = item.get("doc_title") or "Document"

        # Build page info string
        if page_start:
            if page_end and page_end != page_start:
                page_info = f"pages:{page_start}-{page_end}"
            else:
                page_info = f"page:{page_start}"
        else:
            page_info = "page:?"

        # Use section-expanded context if available and not yet included
        section_title = node.get("section_title")
        section_key = (doc_id_val, section_title) if section_title else None
        if section_key and section_key in section_context_cache and section_context_cache[section_key]:
            if section_key in seen_sections:
                # Already included this section's full context, skip this chunk
                continue
            seen_sections.add(section_key)
            content = section_context_cache[section_key]
        else:
            content = node.get("combined_context") or node.get("text_content", "")[:3500]

        prefix = f"[Doc:{doc_id_val} {page_info}]\n"
        block_text = prefix + content

        if total_chars + len(block_text) > max_chars:
            remaining = max_chars - total_chars
            if dynamic_budget_on() and remaining > 1500:
                block_text = block_text[:remaining] + "\n[...cut to fit the context budget]"
                content = content[:max(remaining - len(prefix), 0)]
            else:
                break

        context_parts.append(block_text)
        total_chars += len(block_text)

        # Add to sources list (for citation display)
        # Extract first meaningful line as title
        first_lines = [l.strip() for l in content.split('\n') if l.strip() and len(l.strip()) > 10]
        title = first_lines[0][:60] + "..." if first_lines else f"Section {len(sources)+1}"
        excerpt = content[:150].strip() + "..." if len(content) > 150 else content.strip()

        sources.append({
            "page": page_start,
            "page_end": page_end if page_end != page_start else None,
            "title": title,
            "excerpt": excerpt,
            "doc_id": doc_id_val,
            "doc_title": doc_title_val,
            # Hierarchy fields
            "chapter": node.get("chapter_title"),
            "section": node.get("section_title"),
            "content_type": node.get("content_type", "narrative"),
        })

    context = "\n\n---\n\n".join(context_parts)
    print(f"📄 Built context: {len(context_parts)} blocks, {total_chars} chars, {len(sources)} sources")
    mark("format")
    _summary("retrieval")

    return context, sources


def retrieve_context(
    query_text: str,
    user_id: str = None,    # User ID for document isolation
    doc_id: str = None,     # Optional: scope to single document
    index_name: str = "contentBlockEmbeddingIdx",
    k: int = 8,             # Candidates to fetch (RRF will rank them)
    min_score: float = 0.018,  # RRF threshold - filters low-quality matches
    min_vector_score: float = 0.60,  # Vector similarity threshold - 0.60 filters unrelated (0.55) while keeping relevant (0.65+)
    max_chars: int = 12000     # Character budget (~3000 tokens)
) -> str:
    """
    Retrieve context using Hybrid Search (Vector + Keyword + RRF).
    
    Args:
        query_text: User query string
        user_id: User ID to filter documents (None = all documents, for testing)
        doc_id: Optional document ID to scope chat to single document
        index_name: Name of Neo4j vector index
        k: Number of candidate results to fetch
        min_score: Minimum RRF score threshold (0.033 max, 0.018 ≈ top 3-4)
        min_vector_score: Minimum vector similarity (0.0-1.0). 0.65 filters out unrelated queries
        max_chars: Character budget for context (~4 chars = 1 token)
    
    Returns:
        Formatted context string with provenance headers
    """
    driver = get_neo4j_driver()
    
    # Generate query embedding
    print("🔍 Generating query embedding...")
    qvec = embed_text(query_text)
    
    if not qvec:
        print("❌ Failed to generate query embedding")
        return ""
    
    # Choose query based on whether user_id is provided
    if user_id:
        scope = f"doc: {doc_id}" if doc_id else "all docs"
        print(f"🔎 Running User-Scoped Hybrid Search (user: {user_id}, {scope}, min_vec: {min_vector_score})")
        query = RETRIEVAL_QUERY
    else:
        print(f"🔎 Running Global Hybrid Search (no user filter - testing mode, min_vec: {min_vector_score})")
        query = RETRIEVAL_QUERY_NO_USER
    
    with driver.session() as session:
        try:
            result = session.run(
                query,
                qvec=qvec,
                query_text=query_text,
                index_name=index_name,
                limit=k,
                min_vector_score=min_vector_score,  # New parameter for vector similarity filter
                user_id=user_id or "",  # Pass empty string if None
                doc_id=doc_id or ""      # Pass empty string for all docs
            )
            
            items = [
                {
                    "node": dict(record["candidate"]),
                    "score": record["score"]
                }
                for record in result
            ]
            
            print(f"✅ Fetched {len(items)} candidates via Hybrid Search")
            
            # Filter by RRF score threshold (quality gate)
            pre_filter_count = len(items)
            items = [item for item in items if item["score"] >= min_score]
            
            # If nothing passes the threshold, we have NO relevant context
            # This allows HITL to trigger and offer web search
            if not items:
                print(f"⚠️  0/{pre_filter_count} passed score threshold (>= {min_score}) - no relevant context")
            else:
                print(f"✅ {len(items)}/{pre_filter_count} passed score threshold (>= {min_score})")
            
        except Exception as e:
            print(f"❌ Neo4j query failed: {e}")
            print("💡 Hint: Did you run 'CREATE FULLTEXT INDEX contentBlockFulltextIdx ...'?")
            return ""
    
    # Build context with deduplication and token budget
    seen_block_ids = set()
    context_parts = []
    total_chars = 0
    
    for item in items:
        node = item["node"]
        block_id = node.get("block_id", "unknown")
        
        # Deduplicate
        if block_id in seen_block_ids:
            continue
        seen_block_ids.add(block_id)
        
        # Format with provenance (Updated for new schema)
        doc_id = node.get("doc_id", "?")
        
        # Handle page fields from different ingestion sources:
        # - Llama ingestion: page_start, page_end
        # - Old unstructured.io: page_from, page_to, page_number
        page_start = node.get("page_start")
        page_end = node.get("page_end")
        
        if page_start is not None:
            if page_end and page_end != page_start:
                page_info = f"pages:{page_start}-{page_end}"
            else:
                page_info = f"page:{page_start}"
        else:
            # Fallback for older data
            page_num = node.get("page_number")
            if page_num is not None:
                page_info = f"page:{page_num}"
            else:
                page_from = node.get("page_from")
                page_to = node.get("page_to")
                page_info = f"pgs:{page_from}-{page_to}" if page_from and page_to else "page:?"
        
        # Prefix: [Doc:xyz page:5] [RRF Score: 0.03]
        prefix = f"[Doc:{doc_id} {page_info}] [RRF Score: {item['score']:.4f}]\n"
        
        # Use combined_context (same content that was embedded for semantic match)
        # Fallback to text_content with reasonable truncation
        content = node.get("combined_context") or node.get("text_content", "")[:3500]
        
        block_text = prefix + content
        
        # Check character budget
        if total_chars + len(block_text) > max_chars:
            print(f"⚠️  Token budget reached, stopping at {len(context_parts)} blocks")
            break
        
        context_parts.append(block_text)
        total_chars += len(block_text)
    
    context = "\n\n---\n\n".join(context_parts)
    print(f"📄 Built context: {len(context_parts)} blocks, {total_chars} chars")
    
    return context


def retrieve_with_concept_boost(
    query_text: str,
    user_id: str,
    doc_id: str,
    k: int = 5,
    max_chars: int = 12000,
    similarity_threshold: float = 0.5,
) -> str:
    """
    Concept-boosted retrieval: normal hybrid search + content from weak concepts.
    Only boosts weak concepts that are semantically related to the query (cosine > threshold).
    """
    # Normal hybrid search first
    base_context = retrieve_context(query_text, user_id=user_id, doc_id=doc_id, k=k, max_chars=max_chars // 2)

    # Generate query embedding for similarity comparison
    query_embedding = embed_text(query_text)
    if not query_embedding:
        return base_context

    # Find user's weak concepts (with embeddings) and fetch content that teaches them
    driver = get_neo4j_driver()
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (u:User {id: $uid})-[m:HAS_MASTERY]->(c:Concept {doc_id: $doc_id})
                WHERE m.last_seen IS NULL OR
                      m.raw_score * exp(-coalesce(m.decay_factor, 0.05)
                      * duration.inDays(date(m.last_seen), date()).days) < 0.5
                WITH c ORDER BY m.raw_score ASC LIMIT 5
                MATCH (cb:ContentBlock)-[:TEACHES]->(c)
                RETURN DISTINCT cb.combined_context AS content,
                       c.name AS concept_name,
                       c.embedding AS concept_embedding,
                       cb.block_id AS block_id
                LIMIT 5
                """,
                uid=user_id,
                doc_id=doc_id
            )

            boost_parts = []
            for r in result:
                content = r["content"]
                concept_emb = r["concept_embedding"]
                if not content or not concept_emb:
                    continue

                # Cosine similarity gate: only boost if concept is related to query
                dot = sum(a * b for a, b in zip(query_embedding, concept_emb))
                norm_q = sum(a * a for a in query_embedding) ** 0.5
                norm_c = sum(a * a for a in concept_emb) ** 0.5
                similarity = dot / (norm_q * norm_c) if norm_q and norm_c else 0.0

                if similarity >= similarity_threshold:
                    boost_parts.append(f"[Related context: {r['concept_name']}]\n{content[:2000]}")

            if boost_parts:
                boost_context = "\n\n---\n\n".join(boost_parts)
                return f"{boost_context}\n\n---\n\n{base_context}"
    except Exception as e:
        print(f"⚠️ Concept boost failed: {e}")
    finally:
        driver.close()

    return base_context


def search_contentblocks(
    query_text: str,
    top_k: int = 10
) -> List[Dict[str, Any]]:
    """
    Debug function: Returns raw blocks using Hybrid Search.
    """
    driver = get_neo4j_driver()
    qvec = embed_text(query_text)
    
    if not qvec:
        return []
    
    # Re-use the hybrid query for consistency
    with driver.session() as session:
        result = session.run(
            RETRIEVAL_QUERY,
            qvec=qvec,
            query_text=query_text,
            index_name="contentBlockEmbeddingIdx",
            k=top_k
        )
        
        return [
            {
                "block_id": record["candidate"].get("block_id"),
                "text": record["candidate"].get("text_content", "")[:200],
                "score": record["score"],
                "page": record["candidate"].get("page_number")
            } 
            for record in result
        ]




if __name__ == "__main__":
    print("🧪 Testing retrieval module...")
    
    # Test query
    test_query = "Explain the process of photosynthesis"
    
    print(f"\n🔍 Query: {test_query}\n")
    
    # Test context retrieval with k=10 (pure vector search)
    context = retrieve_context(test_query, k=10)
    
    if context:
        print("\n📄 RETRIEVED CONTEXT:")
        print("=" * 80)
        print(context)
        print("=" * 80)
    else:
        print("❌ No context retrieved")
    
    # Test simple search
    print("\n\n🔍 Testing simple vector search...")
    blocks = search_contentblocks(test_query, top_k=3)
    
    if blocks:
        print(f"\n✅ Found {len(blocks)} blocks:")
        for i, block in enumerate(blocks, 1):
            print(f"\n{i}. Block: {block['block_id']}")
            print(f"   Score: {block['score']:.3f}")
            print(f"   Pages: {block['page_from']}-{block['page_to']}")
            print(f"   Text: {block['text'][:200]}...")
    else:
        print("❌ No blocks found")
