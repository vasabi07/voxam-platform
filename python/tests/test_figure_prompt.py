"""
Bundle 2 scope-test: figure-question prompt structure.

Verifies the orienting-clause instructions render correctly into the prompt
sent to the question-generation LLM (gpt-oss-120b via Cerebras).

Run: uv run python -m pytest tests/test_figure_prompt.py -v
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _build_figure_instruction(figure_map: dict) -> str:
    """Replica of the inline figure_instruction assembly in
    IngestionPipeline._generate_questions_for_block. Kept here so we can
    snapshot the prompt without firing up the whole pipeline."""
    if not figure_map:
        return ""
    max_figure = max(figure_map.keys())
    figure_lines = []
    for fig_num in sorted(figure_map.keys()):
        fd = figure_map[fig_num]
        desc = (fd.get("description") or "").strip()
        figure_lines.append(
            f"  Figure {fig_num}: {desc[:300] if desc else '(no description)'}"
        )
    figures_listing = "\n".join(figure_lines)
    return f"""
IMPORTANT - This content includes {len(figure_map)} figure(s):
{figures_listing}

When creating questions about a figure:
- Set "figure_ref": N in the JSON (1 to {max_figure}) to link it.
- Begin the question text with ONE orienting sentence describing what the
  figure shows, then ask the actual question. The orientation gives the
  student a moment to look at the image (which renders synchronously when
  the question lands) before processing the prompt — and reads naturally
  through TTS in the voice exam.
- Use the figure description above as your factual basis. Do NOT just say
  "Look at the figure" or "In the diagram below" — describe what is shown.
- GOOD: "The diagram shows a heart with four chambers labeled A through D.
  Which chamber receives oxygenated blood from the lungs?"
- BAD: "Which chamber receives oxygenated blood from the lungs?" (no
  orientation)
- BAD: "Look at Figure 1. Which chamber receives oxygenated blood from
  the lungs?" (vague — describe the figure instead)
- At least 1-2 questions should test understanding of the figures if they
  contain educational content.
"""


class TestFigureInstructionRender:
    def test_empty_figure_map_renders_nothing(self):
        assert _build_figure_instruction({}) == ""

    def test_single_figure(self):
        out = _build_figure_instruction({
            1: {"description": "A pendulum at three positions", "page": 5}
        })
        assert "Figure 1: A pendulum at three positions" in out
        assert "1 to 1" in out  # max_figure==1
        assert "ONE orienting sentence" in out
        assert "TTS" in out
        assert "GOOD:" in out and "BAD:" in out

    def test_multi_figure_listing(self):
        out = _build_figure_instruction({
            1: {"description": "A heart with four chambers", "page": 1},
            2: {"description": "Cross-section of an artery", "page": 2},
            3: {"description": "Capillary bed", "page": 3},
        })
        # Each figure shows up under its number
        assert "Figure 1: A heart with four chambers" in out
        assert "Figure 2: Cross-section of an artery" in out
        assert "Figure 3: Capillary bed" in out
        assert "1 to 3" in out
        # Listing precedes the rule block
        assert out.index("Figure 1") < out.index("ONE orienting sentence")

    def test_long_description_truncated(self):
        long_desc = "x" * 500
        out = _build_figure_instruction({1: {"description": long_desc}})
        # Truncated to 300 chars
        assert "x" * 300 in out
        assert "x" * 301 not in out

    def test_missing_description_uses_placeholder(self):
        out = _build_figure_instruction({1: {"description": None}})
        assert "(no description)" in out

    def test_anti_examples_are_present(self):
        """The prompt must call out the lazy 'Look at the figure' pattern
        as BAD or LLMs default to it."""
        out = _build_figure_instruction({1: {"description": "A graph"}})
        assert 'Look at the figure' in out  # the BAD example
        assert 'Look at Figure 1' in out
        # The orienting sentence rule is required
        assert "Begin the question text with ONE orienting sentence" in out

    def test_actual_pipeline_uses_same_logic(self):
        """Pull the actual prompt-builder closure indirectly by inspecting
        the source of _generate_questions_for_block — guards against drift
        between this test's local replica and the production code."""
        import inspect
        from ingestion_workflow import IngestionPipeline
        src = inspect.getsource(IngestionPipeline._generate_questions)
        # Same key fragments appear in production
        assert "ONE orienting sentence" in src
        assert "Look at the figure" in src
        assert "figure_ref" in src
