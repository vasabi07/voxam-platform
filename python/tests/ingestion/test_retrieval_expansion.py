"""
Tests for section-sibling retrieval expansion (4 tests).

The fake session answers by query (vector leg, keyword leg, sibling query) because the user-scoped
search now runs the two legs separately (decision 0020).

Covers: sibling fetching, deduplication across same-section chunks,
graceful handling when no section_title, and non-fatal sibling query failure.
"""

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))


def _make_neo4j_record(text_content, section_title=None, chunk_index=0,
                       doc_id="doc-1", block_id=None, page_start=1):
    """Helper: build a dict that looks like a Neo4j record's candidate node."""
    return {
        "text_content": text_content,
        "combined_context": text_content,
        "section_title": section_title,
        "chapter_title": "Chapter 1",
        "chunk_index": chunk_index,
        "block_id": block_id or f"block-{chunk_index}",
        "page_start": page_start,
        "page_end": page_start,
        "content_type": "narrative",
    }


def _mock_main_query_result(items):
    """Build the rows the vector leg returns from (node_dict, score, doc_id, doc_title) tuples."""
    return [
        {"node": node, "doc_id": doc_id, "doc_title": doc_title, "leg_score": score}
        for node, score, doc_id, doc_title in items
    ]


def _routed_run(vector_rows, keyword_rows=None, sibling_rows=None, sibling_error=None):
    """A fake session.run that answers by query: vector leg, keyword leg, or the sibling query."""
    import retrieval

    def run(query, **params):
        if query is retrieval.VECTOR_LEG_QUERY:
            return vector_rows
        if query is retrieval.KEYWORD_LEG_QUERY:
            return keyword_rows or []
        if sibling_error is not None:
            raise sibling_error
        return sibling_rows or []

    return run


# -----------------------------------------------------------------------
# Test 21: Section siblings are fetched and included in context
# -----------------------------------------------------------------------
def test_section_siblings_fetched():
    """When a matched chunk has section_title, sibling chunks from that section should appear in context."""
    main_node = _make_neo4j_record(
        "Matched chunk about photosynthesis",
        section_title="Light Reactions",
        doc_id="doc-1",
    )

    sibling_records = [
        {"text": "Sibling chunk 1: chlorophyll absorbs light", "idx": 0},
        {"text": "Sibling chunk 2: water is split into H and O", "idx": 1},
        {"text": "Sibling chunk 3: ATP is produced", "idx": 2},
    ]

    main_results = _mock_main_query_result([
        (main_node, 0.05, "doc-1", "Biology Notes"),
    ])

    mock_driver = MagicMock()
    mock_session = MagicMock()
    mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
    mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)

    # vector leg -> main result; keyword leg -> nothing; anything else -> sibling query
    mock_session.run.side_effect = _routed_run(main_results, sibling_rows=sibling_records)

    with (
        patch("retrieval.get_neo4j_driver", return_value=mock_driver),
        patch("retrieval.embed_text", return_value=[0.1] * 1536),
    ):
        from retrieval import retrieve_context_with_sources

        context, sources = retrieve_context_with_sources(
            "What are light reactions?",
            user_id="user-1",
            doc_id="doc-1",
        )

    # All 3 sibling texts should be in the combined context
    assert "chlorophyll absorbs light" in context
    assert "water is split" in context
    assert "ATP is produced" in context


# -----------------------------------------------------------------------
# Test 22: Section deduplication — same section text appears once
# -----------------------------------------------------------------------
def test_section_deduplication():
    """Two matched chunks from the same section → section text appears only once."""
    node1 = _make_neo4j_record("Chunk A about entropy", section_title="Entropy", block_id="b1")
    node2 = _make_neo4j_record("Chunk B about entropy", section_title="Entropy", block_id="b2", chunk_index=1)

    main_results = _mock_main_query_result([
        (node1, 0.05, "doc-1", "Physics"),
        (node2, 0.04, "doc-1", "Physics"),
    ])

    sibling_texts = [
        {"text": "Section on entropy: full text sibling 1", "idx": 0},
        {"text": "Section on entropy: full text sibling 2", "idx": 1},
    ]

    mock_driver = MagicMock()
    mock_session = MagicMock()
    mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
    mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)

    mock_session.run.side_effect = _routed_run(main_results, sibling_rows=sibling_texts)

    with (
        patch("retrieval.get_neo4j_driver", return_value=mock_driver),
        patch("retrieval.embed_text", return_value=[0.1] * 1536),
    ):
        from retrieval import retrieve_context_with_sources

        context, sources = retrieve_context_with_sources(
            "entropy", user_id="user-1", doc_id="doc-1",
        )

    # The sibling section text should appear, but only once
    count = context.count("Section on entropy: full text sibling 1")
    assert count == 1, f"Expected section text to appear once, appeared {count} times"


# -----------------------------------------------------------------------
# Test 23: Retrieval works when chunks have no section_title
# -----------------------------------------------------------------------
def test_retrieval_graceful_when_no_sections():
    """Chunks without section_title → no sibling query, context still returned."""
    node = _make_neo4j_record("Plain text without sections", section_title=None)

    main_results = _mock_main_query_result([
        (node, 0.05, "doc-1", "Notes"),
    ])

    mock_driver = MagicMock()
    mock_session = MagicMock()
    mock_driver.session.return_value.__enter__ = MagicMock(return_value=mock_session)
    mock_driver.session.return_value.__exit__ = MagicMock(return_value=False)
    mock_session.run.side_effect = _routed_run(main_results)

    with (
        patch("retrieval.get_neo4j_driver", return_value=mock_driver),
        patch("retrieval.embed_text", return_value=[0.1] * 1536),
    ):
        from retrieval import retrieve_context_with_sources

        context, sources = retrieve_context_with_sources(
            "test query", user_id="user-1",
        )

    assert "Plain text without sections" in context
    # Only the two search legs ran (vector, keyword); no sibling query
    assert mock_session.run.call_count == 2


# -----------------------------------------------------------------------
# Test 24: Sibling query failure is non-fatal
# -----------------------------------------------------------------------
def test_section_expansion_failure_nonfatal():
    """If sibling query raises, retrieval still returns results from original chunks."""
    node = _make_neo4j_record(
        "Original chunk text survives failure",
        section_title="Broken Section",
    )

    main_results = _mock_main_query_result([
        (node, 0.05, "doc-1", "Notes"),
    ])

    mock_driver = MagicMock()

    # We need two separate session contexts: one for main, one for siblings
    main_session = MagicMock()
    main_session.run.side_effect = _routed_run(main_results)

    sibling_session = MagicMock()
    sibling_session.run.side_effect = Exception("Neo4j sibling query exploded")

    # Track which call we're on
    call_count = {"n": 0}

    def session_factory():
        ctx = MagicMock()
        call_count["n"] += 1
        if call_count["n"] == 1:
            ctx.__enter__ = MagicMock(return_value=main_session)
        else:
            ctx.__enter__ = MagicMock(return_value=sibling_session)
        ctx.__exit__ = MagicMock(return_value=False)
        return ctx

    mock_driver.session.side_effect = session_factory

    with (
        patch("retrieval.get_neo4j_driver", return_value=mock_driver),
        patch("retrieval.embed_text", return_value=[0.1] * 1536),
    ):
        from retrieval import retrieve_context_with_sources

        context, sources = retrieve_context_with_sources(
            "test query", user_id="user-1", doc_id="doc-1",
        )

    # Even though sibling query failed, original chunk text should be present
    assert "Original chunk text survives failure" in context
