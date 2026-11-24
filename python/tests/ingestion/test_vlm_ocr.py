"""Unit tests for the VLM OCR path (pure parts only; no network)."""
import fitz

from ingestion_workflow import _classify_heading
from lib.vlm_ocr import _apply_figures, _strip_running_headers, _valid_bbox


def _page(md: str, index: int):
    return {"index": index, "markdown": md, "images": []}


def test_valid_bbox_pads_and_rejects_tiny_boxes():
    box = _valid_bbox(["100", "200", "500", "600"])
    assert box == [75.0, 175.0, 525.0, 625.0]
    assert _valid_bbox(["100", "100", "120", "400"]) is None  # 20 wide: not a figure
    assert _valid_bbox(["a", "b", "c", "d"]) is None


def test_valid_bbox_clamps_to_page_and_swaps_reversed_corners():
    box = _valid_bbox([990, 990, 10, 10])
    assert box == [0.0, 0.0, 1000.0, 1000.0]


def test_running_header_dropped_everywhere_but_page_one():
    pages = [
        _page("# Science\n## 6.1 Real section\ntext", 0),
        _page("# Science\nmore text", 1),
        _page("## 6.2 Another\n# Science\nmore", 2),
        _page("# Science\nlast", 3),
    ]
    removed = _strip_running_headers(pages)
    assert removed == 3
    assert "# Science" in pages[0]["markdown"]  # page 1 keeps it (could be the title)
    for p in pages[1:]:
        assert "# Science" not in p["markdown"]
    assert "## 6.2 Another" in pages[2]["markdown"]


def test_heading_on_only_two_pages_is_kept():
    pages = [_page("# Summary of units", 0), _page("# Summary of units", 1), _page("text", 2)]
    assert _strip_running_headers(pages) == 0


def test_figure_marker_without_bbox_becomes_caption_only():
    doc = fitz.open()
    page = doc.new_page()
    md, images, dropped = _apply_figures("before\n[FIGURE] Figure 1 A cell\nafter", 0, page, True)
    assert images == []
    assert dropped == 1
    assert "*Figure 1 A cell*" in md
    assert "[FIGURE" not in md


def test_figure_marker_with_bbox_is_cropped_and_linked():
    doc = fitz.open()
    page = doc.new_page()
    md, images, dropped = _apply_figures(
        "intro\n[FIGURE bbox=[100,100,600,500]] Figure 2.1 Circuit\noutro", 2, page, True
    )
    assert dropped == 0
    assert len(images) == 1
    assert images[0]["id"] == "img-3-1.jpeg"
    assert images[0]["image_base64"].startswith("data:image/jpeg;base64,")
    assert "![img-3-1.jpeg](img-3-1.jpeg)" in md
    assert "*Figure 2.1 Circuit*" in md


def test_example_and_solution_are_callouts_not_sections():
    for text in ("Example 3.1", "EXAMPLE 3.5", "Solved Example 2", "Solution", "Solution:"):
        assert _classify_heading(text)["is_real_heading"] is False, text
    # Real headings that merely contain these words stay real.
    assert _classify_heading("Solutions of Linear Equations")["is_real_heading"] is True
    assert _classify_heading("3.5 DRIFT OF ELECTRONS")["is_real_heading"] is True
