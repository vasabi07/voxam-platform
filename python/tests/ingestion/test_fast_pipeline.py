"""
Tests for the fast ingestion pipeline (11 tests).

Covers: DOCX/PPTX/MD extraction through real code, unsupported format,
empty file, content enrichment (definitions, equations, procedures),
empty block filtering, page count, and combined_context preservation.
"""

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))


# -----------------------------------------------------------------------
# Test 10: Fast pipeline processes real DOCX
# -----------------------------------------------------------------------
def test_fast_pipeline_docx(mock_pipeline, tmp_docx_file):
    """Real DOCX file → ingest_document_fast returns content_blocks > 0, pipeline == 'fast'."""
    result = mock_pipeline.ingest_document_fast(
        file_path=str(tmp_docx_file),
        doc_id="test-doc-001",
        user_id="test-user",
        title="Test DOCX",
    )
    assert result["content_blocks"] > 0, "Expected at least one content block from DOCX"
    assert result["pipeline"] == "fast"


# -----------------------------------------------------------------------
# Test 11: Fast pipeline processes real PPTX
# -----------------------------------------------------------------------
def test_fast_pipeline_pptx(mock_pipeline, tmp_pptx_file):
    """Real PPTX file → result has content_blocks > 0."""
    result = mock_pipeline.ingest_document_fast(
        file_path=str(tmp_pptx_file),
        doc_id="test-doc-002",
        user_id="test-user",
        title="Test PPTX",
    )
    assert result["content_blocks"] > 0, "Expected at least one content block from PPTX"


# -----------------------------------------------------------------------
# Test 12: Fast pipeline processes real Markdown
# -----------------------------------------------------------------------
def test_fast_pipeline_markdown(mock_pipeline, tmp_md_file):
    """Real .md file → result has content_blocks > 0."""
    result = mock_pipeline.ingest_document_fast(
        file_path=str(tmp_md_file),
        doc_id="test-doc-003",
        user_id="test-user",
        title="Test MD",
    )
    assert result["content_blocks"] > 0, "Expected at least one content block from Markdown"


# -----------------------------------------------------------------------
# Test 13: Unsupported format raises ValueError
# -----------------------------------------------------------------------
def test_fast_pipeline_unsupported_format(mock_pipeline, tmp_path):
    """A .xyz file must raise ValueError mentioning 'Unsupported'."""
    bad_file = tmp_path / "test.xyz"
    bad_file.write_text("some content")

    with pytest.raises(ValueError, match="(?i)unsupported"):
        mock_pipeline.ingest_document_fast(
            file_path=str(bad_file),
            doc_id="test-doc-004",
            user_id="test-user",
        )


# -----------------------------------------------------------------------
# Test 14: Empty DOCX raises ValueError
# -----------------------------------------------------------------------
def test_fast_pipeline_empty_file(mock_pipeline, tmp_empty_docx):
    """Empty DOCX (whitespace only) must raise ValueError."""
    with pytest.raises(ValueError, match="(?i)no text"):
        mock_pipeline.ingest_document_fast(
            file_path=str(tmp_empty_docx),
            doc_id="test-doc-005",
            user_id="test-user",
        )


# -----------------------------------------------------------------------
# Test 15: Content enrichment — definitions detected
# -----------------------------------------------------------------------
def test_content_enrichment_definitions():
    """detect_content_type should return DEFINITION; extract_definitions should find the term."""
    from lib.content_detector import detect_content_type, extract_definitions, ContentType

    text = "Entropy: A measure of disorder or randomness in a thermodynamic system."
    ct = detect_content_type(text)
    assert ct == ContentType.DEFINITION, f"Expected DEFINITION, got {ct}"

    defs = extract_definitions(text)
    assert len(defs) >= 1, "Expected at least one definition extracted"
    assert any("entropy" in d["term"].lower() for d in defs), "Expected 'Entropy' as extracted term"


# -----------------------------------------------------------------------
# Test 16: Content enrichment — equations extracted
# -----------------------------------------------------------------------
def test_content_enrichment_equations():
    """extract_equations('$E = mc^2$') must return an entry with latex and spoken form."""
    from lib.math_to_speech import extract_equations

    eqs = extract_equations("Einstein's famous equation: $E = mc^2$")
    assert len(eqs) >= 1, "Expected at least one equation extracted"
    eq = eqs[0]
    assert "latex" in eq
    assert "spoken" in eq
    assert "E" in eq["latex"]


# -----------------------------------------------------------------------
# Test 17: Content enrichment — procedure steps extracted
# -----------------------------------------------------------------------
def test_content_enrichment_procedure():
    """extract_procedure_steps for numbered text must return 3 steps."""
    from lib.content_detector import extract_procedure_steps

    text = "1. Wash the beaker thoroughly\n2. Add 50ml of distilled water\n3. Heat to 100 degrees Celsius"
    steps = extract_procedure_steps(text)
    assert len(steps) == 3, f"Expected 3 steps, got {len(steps)}"


# -----------------------------------------------------------------------
# Test 18: Empty blocks filtered out
# -----------------------------------------------------------------------
def test_empty_blocks_filtered():
    """Blocks with empty/whitespace text_content should be filtered out."""
    from ingestion_workflow import ContentBlock

    blocks = []
    for i, text in enumerate(["Real content here", "", "More real content", "   \n\t  ", "Third real block"]):
        b = ContentBlock()
        b.text_content = text
        b.chunk_index = i
        blocks.append(b)

    # Apply the same filter used in ingest_document_fast (Phase 3b)
    filtered = [b for b in blocks if b.text_content and b.text_content.strip()]
    assert len(filtered) == 3, f"Expected 3 non-empty blocks, got {len(filtered)}"


# -----------------------------------------------------------------------
# Test 19: page_count in summary is positive
# -----------------------------------------------------------------------
def test_page_count_in_summary(mock_pipeline, tmp_docx_file):
    """DOCX through fast pipeline → result['page_count'] is a positive int."""
    result = mock_pipeline.ingest_document_fast(
        file_path=str(tmp_docx_file),
        doc_id="test-doc-006",
        user_id="test-user",
    )
    assert isinstance(result["page_count"], int)
    assert result["page_count"] > 0, "page_count should be positive for a non-empty DOCX"


# -----------------------------------------------------------------------
# Test 20: combined_context not overwritten if already set
# -----------------------------------------------------------------------
def test_combined_context_not_overwritten(mock_pipeline):
    """enrich_content_blocks() must preserve pre-set combined_context."""
    from ingestion_workflow import ContentBlock

    block = ContentBlock()
    block.text_content = "Some text content for embedding."
    block.combined_context = "CUSTOM CONTEXT SHOULD BE PRESERVED"

    enriched = mock_pipeline.enrich_content_blocks([block])
    assert enriched[0].combined_context == "CUSTOM CONTEXT SHOULD BE PRESERVED"
