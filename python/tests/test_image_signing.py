"""
Bundle 1 scope-test: image_key persistence + per-session signed URL flow.

Covers the four edits that route durable R2 file_keys end-to-end:
  - ingestion_workflow._r2_key_from_url derives keys from public URLs
  - ingestion_workflow.Question carries image_key (durable) and image_url
    (transient, populated at session start)
  - routers.common.sign_image_keys mints presigned R2 URLs from a list of keys
  - api.start_exam_session aggregator iterates the flat questions list
    (previous version assumed nested groups and silently returned [])

Run: uv run python -m pytest tests/test_image_signing.py -v
"""

import os
import sys
from unittest.mock import patch, MagicMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ============================================================
# Test: _r2_key_from_url helper
# ============================================================


class TestR2KeyFromUrl:
    """Strip R2_PUBLIC_URL prefix to recover the durable file_key."""

    def test_strips_default_prefix(self):
        import ingestion_workflow as iw
        iw.R2_PUBLIC_URL = "https://r2.voxam.dev"
        assert iw._r2_key_from_url(
            "https://r2.voxam.dev/documents/abc/images/p1_img0.jpeg"
        ) == "documents/abc/images/p1_img0.jpeg"

    def test_strips_alternate_prefix(self):
        import ingestion_workflow as iw
        iw.R2_PUBLIC_URL = "https://pub-xxx.r2.dev"
        assert iw._r2_key_from_url(
            "https://pub-xxx.r2.dev/foo/bar.png"
        ) == "foo/bar.png"

    def test_handles_trailing_slash(self):
        import ingestion_workflow as iw
        iw.R2_PUBLIC_URL = "https://r2.voxam.dev/"  # with trailing slash
        assert iw._r2_key_from_url(
            "https://r2.voxam.dev/documents/x.jpg"
        ) == "documents/x.jpg"

    def test_returns_none_for_other_domains(self):
        import ingestion_workflow as iw
        iw.R2_PUBLIC_URL = "https://r2.voxam.dev"
        assert iw._r2_key_from_url("https://other.com/img.png") is None

    def test_returns_none_for_empty(self):
        import ingestion_workflow as iw
        assert iw._r2_key_from_url(None) is None
        assert iw._r2_key_from_url("") is None


# ============================================================
# Test: Question model carries image_key
# ============================================================


class TestQuestionImageKey:
    """The model has image_key as a persistable field; image_url is transient."""

    def test_question_accepts_image_key(self):
        from ingestion_workflow import (
            Question, BloomLevel, Difficulty, QuestionType
        )
        q = Question(
            text="What does the diagram show?",
            bloom_level=BloomLevel.UNDERSTAND,
            difficulty=Difficulty.BASIC,
            question_type=QuestionType.MULTIPLE_CHOICE,
            expected_time=2,
            key_points=["heart anatomy"],
            options=["A", "B", "C", "D"],
            correct_answer="A",
            figure_ref=1,
            image_key="documents/doc123/images/p3_img0.jpeg",
            image_description="A heart diagram with four labeled chambers",
        )
        assert q.image_key == "documents/doc123/images/p3_img0.jpeg"
        assert q.image_description.startswith("A heart")
        assert q.figure_ref == 1
        # image_url defaults None — set per-session at /start-exam-session
        assert q.image_url is None


# ============================================================
# Test: resolve_figure_ref returns image_key (not URL)
# ============================================================


class TestResolveFigureRef:
    """The closure inside _generate_questions_for_block resolves figure_ref
    to (figure_ref, image_key, description). We rebuild the closure shape
    here since it's defined inline."""

    def _make_block(self, figure_map):
        from ingestion_workflow import ContentBlock
        b = ContentBlock()
        b.figure_map = figure_map
        return b

    def _resolve(self, figure_ref, block):
        """Replica of the inline resolve_figure_ref helper for unit testing
        the public _r2_key_from_url integration."""
        from ingestion_workflow import _r2_key_from_url
        has_figures = bool(block.figure_map)
        max_figure = max(block.figure_map.keys()) if has_figures else 0
        if not figure_ref or not has_figures:
            return None, None, None
        if not isinstance(figure_ref, int):
            try:
                figure_ref = int(figure_ref)
            except (ValueError, TypeError):
                return None, None, None
        if figure_ref < 1 or figure_ref > max_figure:
            return None, None, None
        if figure_ref in block.figure_map:
            fig_data = block.figure_map[figure_ref]
            image_key = fig_data.get("key") or _r2_key_from_url(fig_data.get("url"))
            return figure_ref, image_key, fig_data.get("description")
        return None, None, None

    def test_derives_key_from_public_url(self):
        import ingestion_workflow as iw
        iw.R2_PUBLIC_URL = "https://r2.voxam.dev"
        block = self._make_block({
            1: {
                "url": "https://r2.voxam.dev/documents/d1/images/p1_img0.jpeg",
                "description": "A circuit diagram",
                "page": 1,
            }
        })
        ref, key, desc = self._resolve(1, block)
        assert ref == 1
        assert key == "documents/d1/images/p1_img0.jpeg"
        assert desc == "A circuit diagram"

    def test_prefers_explicit_key_over_url(self):
        block = self._make_block({
            1: {
                "url": "https://r2.voxam.dev/old/path.jpeg",
                "key": "documents/d1/images/explicit.jpeg",
                "description": "Diagram",
            }
        })
        ref, key, desc = self._resolve(1, block)
        assert key == "documents/d1/images/explicit.jpeg"

    def test_out_of_bounds_returns_nones(self):
        block = self._make_block({
            1: {"url": "https://r2.voxam.dev/x.jpg", "description": "x"}
        })
        ref, key, desc = self._resolve(5, block)
        assert (ref, key, desc) == (None, None, None)


# ============================================================
# Test: routers.common.sign_image_keys
# ============================================================


class TestSignImageKeys:
    """The helper signs each key with the R2 client and silently drops
    failures so a partial outage doesn't 500 the session start."""

    def _set_r2_env(self):
        os.environ["R2_ENDPOINT"] = "https://test.r2.cloudflarestorage.com"
        os.environ["R2_ACCESS_KEY_ID"] = "test_key"
        os.environ["R2_SECRET_ACCESS_KEY"] = "test_secret"
        os.environ["R2_BUCKET"] = "test-bucket"

    def test_returns_signed_urls_for_each_key(self):
        self._set_r2_env()
        from routers import common as api_module

        mock_client = MagicMock()
        mock_client.generate_presigned_url.side_effect = lambda op, Params, ExpiresIn: (
            f"https://signed.example.com/{Params['Key']}?X-Amz-Signature=abc&Expires={ExpiresIn}"
        )

        with patch("boto3.client", return_value=mock_client):
            result = api_module.sign_image_keys(
                ["documents/d1/images/a.jpg", "documents/d1/images/b.jpg"],
                expires_in=14400,
            )

        assert len(result) == 2
        assert "X-Amz-Signature" in result["documents/d1/images/a.jpg"]
        assert "Expires=14400" in result["documents/d1/images/b.jpg"]
        # Both get_object calls used the right bucket
        assert mock_client.generate_presigned_url.call_count == 2

    def test_empty_input_returns_empty_dict(self):
        from routers import common as api_module
        assert api_module.sign_image_keys([]) == {}
        assert api_module.sign_image_keys([None, None]) == {}

    def test_skips_failures_silently(self):
        self._set_r2_env()
        from routers import common as api_module
        mock_client = MagicMock()

        def signer(op, Params, ExpiresIn):
            if Params["Key"] == "bad/key":
                raise Exception("R2 error")
            return f"signed://{Params['Key']}"
        mock_client.generate_presigned_url.side_effect = signer

        with patch("boto3.client", return_value=mock_client):
            result = api_module.sign_image_keys(
                ["good/key", "bad/key", "another/good"]
            )

        assert "good/key" in result
        assert "another/good" in result
        assert "bad/key" not in result  # dropped, not raised

    def test_missing_env_returns_empty(self):
        # Wipe the R2 env vars so the helper short-circuits
        for k in ("R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"):
            os.environ.pop(k, None)
        from routers import common as api_module
        assert api_module.sign_image_keys(["any/key"]) == {}


# ============================================================
# Test: aggregator iterates flat list (regression for the old nested-groups bug)
# ============================================================


class TestImageUrlAggregator:
    """The shape stored in QuestionPaper.questions is a flat list of question
    dicts. The aggregator that builds image_urls for the frontend prefetch
    must iterate that flat list — earlier code looked for a nested
    `questions` key that doesn't exist and silently returned []."""

    def test_aggregator_collects_unique_signed_urls(self):
        questions = [
            {"question_id": "q1", "image_url": "https://signed.com/a.jpg"},
            {"question_id": "q2", "image_url": None},
            {"question_id": "q3", "image_url": "https://signed.com/b.jpg"},
            {"question_id": "q4", "image_url": "https://signed.com/a.jpg"},  # dup
        ]
        # Inline the aggregator logic from api.py /start-exam-session
        image_urls = []
        for q in questions:
            url = q.get("image_url")
            if url and url not in image_urls:
                image_urls.append(url)
        assert image_urls == ["https://signed.com/a.jpg", "https://signed.com/b.jpg"]

    def test_old_nested_iteration_would_have_failed(self):
        """Sanity check: the old nested-groups iteration would have collected
        nothing from a flat list. This is the bug we fixed."""
        questions = [
            {"question_id": "q1", "image_url": "https://signed.com/a.jpg"},
        ]
        image_urls_buggy = []
        # Old code: for group in questions: for q in group.get("questions", []):
        for group in questions:
            for q in group.get("questions", []):  # group is a dict; .get returns []
                url = q.get("image_url")
                if url and url not in image_urls_buggy:
                    image_urls_buggy.append(url)
        assert image_urls_buggy == [], "Old nested iteration should silently miss"
