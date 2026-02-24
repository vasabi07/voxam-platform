"""
Shared fixtures for ingestion pipeline tests.

Provides:
- Real document files (DOCX, PPTX, MD) via python-docx / python-pptx
- Empty document fixture
- mock_pipeline: IngestionPipeline with external services patched out
"""

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

# Ensure python/ is on the path so ingestion_workflow etc. can be imported
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))


# ---------------------------------------------------------------------------
# Real document fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def tmp_docx_file(tmp_path):
    """Create a real DOCX with a heading, 2 paragraphs, and a 2x3 table."""
    from docx import Document

    doc = Document()
    doc.add_heading("Chapter 1: Introduction", level=1)
    doc.add_paragraph(
        "Photosynthesis is the biological process by which green plants and certain "
        "organisms convert light energy into chemical energy. This process occurs "
        "primarily in the chloroplasts of plant cells and is essential for life on Earth."
    )
    doc.add_paragraph(
        "The light-dependent reactions take place in the thylakoid membranes and require "
        "sunlight to split water molecules, releasing oxygen and producing ATP and NADPH. "
        "These energy carriers are then used in the Calvin cycle to fix carbon dioxide."
    )

    table = doc.add_table(rows=3, cols=2)
    table.cell(0, 0).text = "Reactant"
    table.cell(0, 1).text = "Product"
    table.cell(1, 0).text = "CO2"
    table.cell(1, 1).text = "Glucose"
    table.cell(2, 0).text = "H2O"
    table.cell(2, 1).text = "O2"

    path = tmp_path / "test_document.docx"
    doc.save(str(path))
    return path


@pytest.fixture
def tmp_pptx_file(tmp_path):
    """Create a real PPTX with 3 slides (title + 2 bullet points each)."""
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    for i in range(1, 4):
        slide = prs.slides.add_slide(prs.slide_layouts[1])  # title + content
        slide.shapes.title.text = f"Slide {i}: Topic {i}"
        body = slide.placeholders[1]
        tf = body.text_frame
        tf.text = f"First key point about topic {i} with enough detail to form a paragraph."
        p = tf.add_paragraph()
        p.text = f"Second key point elaborating on topic {i} with additional context and explanation."

    path = tmp_path / "test_presentation.pptx"
    prs.save(str(path))
    return path


@pytest.fixture
def tmp_md_file(tmp_path):
    """Create a .md file with two ## sections, each having 2 paragraphs."""
    content = (
        "## Section One: Thermodynamics\n\n"
        "The first law of thermodynamics states that energy cannot be created or "
        "destroyed, only transformed from one form to another. This is also known "
        "as the law of conservation of energy.\n\n"
        "In practical terms, this means the total energy of an isolated system "
        "remains constant over time, though it may change forms between kinetic, "
        "potential, thermal, and other types.\n\n"
        "## Section Two: Entropy\n\n"
        "Entropy: A measure of the disorder or randomness in a thermodynamic system. "
        "The second law states that entropy always increases in an isolated system.\n\n"
        "As a system evolves, it tends toward thermodynamic equilibrium, the state "
        "of maximum entropy. This principle explains why heat flows from hot to cold.\n"
    )
    path = tmp_path / "test_notes.md"
    path.write_text(content)
    return path


@pytest.fixture
def tmp_empty_docx(tmp_path):
    """Create a DOCX with only whitespace paragraphs (no real content)."""
    from docx import Document

    doc = Document()
    doc.add_paragraph("   ")
    doc.add_paragraph("\t\n")
    doc.add_paragraph("")

    path = tmp_path / "empty_document.docx"
    doc.save(str(path))
    return path


# ---------------------------------------------------------------------------
# Mocked IngestionPipeline
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_pipeline():
    """
    Return an IngestionPipeline with external services stubbed:
      - get_neo4j_driver  → MagicMock driver
      - embed_text        → [0.1] * 1536
      - create_hierarchy_with_llm → minimal single-chapter hierarchy
      - _generate_questions → []
      - upload_images_to_r2 → {}
      - filter_and_describe_images → same input
      - extract_images_from_pdf → {}
    """
    patches = {
        "neo4j": patch("ingestion_workflow.get_neo4j_driver", return_value=MagicMock()),
        "embed": patch("ingestion_workflow.embed_text", return_value=[0.1] * 1536),
        "hierarchy": patch(
            "ingestion_workflow.create_hierarchy_with_llm",
            return_value={
                "chapters": [{
                    "title": "Chapter 1",
                    "sections": [{"title": "Section 1.1", "chunk_indices": [0]}],
                }]
            },
        ),
        "upload_images": patch("ingestion_workflow.upload_images_to_r2", return_value={}),
        "filter_images": patch(
            "ingestion_workflow.filter_and_describe_images",
            side_effect=lambda x, **kw: x,
        ),
        "extract_images": patch("ingestion_workflow.extract_images_from_pdf", return_value={}),
    }

    mocks = {name: p.start() for name, p in patches.items()}

    # Patch init_chat_model to avoid real LLM init
    init_patch = patch("ingestion_workflow.init_chat_model", return_value=MagicMock())
    mocks["init_chat_model"] = init_patch.start()

    from ingestion_workflow import IngestionPipeline

    pipeline = IngestionPipeline({"vision_llm": "mock", "text_llm": "mock"})

    # Patch instance method _generate_questions to return []
    pipeline._generate_questions = MagicMock(return_value=[])

    # Also patch persist_to_neo4j so we don't need a live DB
    pipeline.persist_to_neo4j = MagicMock()

    yield pipeline

    for p in patches.values():
        p.stop()
    init_patch.stop()
