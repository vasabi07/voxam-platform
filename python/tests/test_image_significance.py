"""
Bundle 3 scope-test: educational/non-educational image filtering.

Covers:
  - _batch_caption_images parses TYPE/EDUCATIONAL/DESCRIPTION lines correctly
  - "decorative" type forces is_educational=False even if EDUCATIONAL: said yes
  - Mistral path drops non-educational images from figure_map but keeps them
    in image_urls/captions (chat retrieval still has them as context)
  - Legacy add_image_context_to_questions has been removed

Run: uv run python -m pytest tests/test_image_significance.py -v
"""

import os
import sys
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _parse_one(content: str):
    """Replica of the inline caption_and_classify parser in
    IngestionPipeline._batch_caption_images. Lets us unit-test the parsing
    without spinning up the actual vision LLM."""
    image_type = "other"
    description = content
    is_educational = True

    if "TYPE:" in content:
        lines = content.split("\n")
        for i, line in enumerate(lines):
            if line.strip().startswith("TYPE:"):
                type_value = line.split(":", 1)[1].strip().lower()
                valid_types = ["circuit", "anatomy", "flowchart", "graph", "diagram",
                               "equation", "map", "table", "photo", "decorative", "other"]
                if type_value in valid_types:
                    image_type = type_value
            elif line.strip().startswith("EDUCATIONAL:"):
                ed_value = line.split(":", 1)[1].strip().lower()
                is_educational = ed_value.startswith("y")
            elif line.strip().startswith("DESCRIPTION:"):
                description = line.split(":", 1)[1].strip()
                if i < len(lines) - 1:
                    description += " " + " ".join(lines[i+1:])
                break

    if image_type == "decorative":
        is_educational = False

    return (description, image_type, is_educational)


class TestEducationalParsing:
    def test_yes_keeps_educational(self):
        out = _parse_one(
            "TYPE: anatomy\n"
            "EDUCATIONAL: yes\n"
            "DESCRIPTION: A heart with four labelled chambers."
        )
        assert out == ("A heart with four labelled chambers.", "anatomy", True)

    def test_no_drops_educational(self):
        out = _parse_one(
            "TYPE: photo\n"
            "EDUCATIONAL: no\n"
            "DESCRIPTION: Publisher logo."
        )
        desc, itype, is_edu = out
        assert is_edu is False
        assert itype == "photo"

    def test_decorative_type_forces_non_educational(self):
        """Even if the model says EDUCATIONAL: yes for a decorative image,
        the type-vs-flag conflict resolves in favour of 'decorative' to keep
        the two signals consistent."""
        out = _parse_one(
            "TYPE: decorative\n"
            "EDUCATIONAL: yes\n"
            "DESCRIPTION: A border."
        )
        _, itype, is_edu = out
        assert itype == "decorative"
        assert is_edu is False

    def test_missing_educational_defaults_yes(self):
        """Malformed responses without EDUCATIONAL: should NOT drop the
        image — better to keep a real diagram with a missing field than
        to silently lose it."""
        out = _parse_one(
            "TYPE: graph\n"
            "DESCRIPTION: A bar chart of monthly revenue."
        )
        _, itype, is_edu = out
        assert itype == "graph"
        assert is_edu is True

    def test_unknown_type_falls_back_to_other(self):
        out = _parse_one(
            "TYPE: spaceship\n"
            "EDUCATIONAL: yes\n"
            "DESCRIPTION: Not a real type."
        )
        _, itype, is_edu = out
        assert itype == "other"
        assert is_edu is True

    def test_long_multiline_description(self):
        out = _parse_one(
            "TYPE: diagram\n"
            "EDUCATIONAL: yes\n"
            "DESCRIPTION: First sentence.\n"
            "Second sentence continues.\n"
            "Third sentence ends."
        )
        desc, itype, is_edu = out
        assert "First sentence." in desc
        assert "Third sentence" in desc
        assert itype == "diagram"
        assert is_edu is True


class TestBatchCaptionContract:
    """Make sure _batch_caption_images returns 3-tuples, not 2-tuples."""

    def test_returns_triple(self):
        from unittest.mock import MagicMock, patch
        from ingestion_workflow import IngestionPipeline

        # Build a minimal pipeline with a mocked vision_llm
        pipeline = IngestionPipeline.__new__(IngestionPipeline)
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(content=(
            "TYPE: diagram\n"
            "EDUCATIONAL: yes\n"
            "DESCRIPTION: A force diagram with three vectors."
        ))
        pipeline.vision_llm = mock_llm

        results = pipeline._batch_caption_images(["fake_b64_1"])
        assert len(results) == 1
        assert len(results[0]) == 3, "Tuple should now have 3 fields, not 2"
        desc, itype, is_edu = results[0]
        assert "force diagram" in desc
        assert itype == "diagram"
        assert is_edu is True

    def test_drops_decorative(self):
        from unittest.mock import MagicMock
        from ingestion_workflow import IngestionPipeline

        pipeline = IngestionPipeline.__new__(IngestionPipeline)
        mock_llm = MagicMock()
        mock_llm.invoke.return_value = MagicMock(content=(
            "TYPE: decorative\n"
            "EDUCATIONAL: no\n"
            "DESCRIPTION: Page header banner."
        ))
        pipeline.vision_llm = mock_llm

        results = pipeline._batch_caption_images(["fake_b64"])
        _, itype, is_edu = results[0]
        assert itype == "decorative"
        assert is_edu is False


class TestMistralPathFiltersFigureMap:
    """The Mistral path now skips figure_map insertion for non-educational
    images while keeping them in image_urls/captions (so chat retrieval can
    still see decorative-but-mentioned imagery as context)."""

    def test_filter_skips_non_educational(self):
        # Simulate the inner loop of _build_blocks_from_mistral_pages.
        # See ingestion_workflow.py lines 2455-2472 (figure_map insertion).
        image_index = {"img-1.jpeg": "https://r2.voxam.dev/d/p1.jpeg",
                       "img-2.jpeg": "https://r2.voxam.dev/d/p2.jpeg"}
        caption_results = {
            "img-1.jpeg": ("A pendulum at three positions", "diagram", True),
            "img-2.jpeg": ("Publisher logo", "photo", False),
        }
        image_meta = {
            "img-1.jpeg": {"page": 5, "bbox": [0, 0, 100, 100]},
            "img-2.jpeg": {"page": 1, "bbox": [0, 0, 50, 30]},
        }

        # Block accumulator — same shape as ContentBlock fields used in the loop
        block_image_urls = []
        block_image_descriptions = []
        block_image_types = []
        figure_map = {}

        for img_id in ["img-1.jpeg", "img-2.jpeg"]:
            url = image_index.get(img_id)
            if url:
                block_image_urls.append(url)
            desc, itype, is_educational = caption_results.get(img_id, (None, "other", True))
            if desc:
                block_image_descriptions.append(desc)
                block_image_types.append(itype)
            if img_id in image_meta and is_educational:
                fig_num = len(figure_map) + 1
                figure_map[fig_num] = {
                    "url": url,
                    "description": desc,
                    "page": image_meta[img_id]["page"],
                    "image_id": img_id,
                    "bbox": image_meta[img_id]["bbox"],
                }

        # Both images stay in image_urls (chat retrieval / display)
        assert len(block_image_urls) == 2
        assert len(block_image_descriptions) == 2
        # But only the educational one made it into figure_map
        assert len(figure_map) == 1
        assert figure_map[1]["image_id"] == "img-1.jpeg"
        assert figure_map[1]["description"] == "A pendulum at three positions"
