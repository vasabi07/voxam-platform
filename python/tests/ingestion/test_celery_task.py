"""
Tests for Celery task behavior (3 tests).

Covers: task calls ingest_document_fast (not legacy), sets PROCESSING
status before pipeline, and sets READY + pageCount on success.
"""

import importlib
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock, AsyncMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))


def _make_pipeline_result(**overrides):
    """Build a standard successful pipeline result dict."""
    base = {
        "content_blocks": 10, "chapters": 2, "sections": 4, "questions": 20,
        "images_extracted": 3, "images_uploaded": 3, "images_matched": 2,
        "page_count": 5, "skipped_empty_blocks": 1, "orphan_chunks": 0,
        "image_description_failures": 0, "elapsed_seconds": 12.5,
        "title": "Test Document",
    }
    base.update(overrides)
    return base


def _run_task(pipeline_result=None):
    """
    Run ingest_document with all external services mocked.
    Patches at *source module* level since the task uses local imports.
    Returns (result, mock_pipeline_instance, mock_table).
    """
    if pipeline_result is None:
        pipeline_result = _make_pipeline_result()

    mock_pipeline = MagicMock()
    mock_pipeline.ingest_document_fast.return_value = pipeline_result

    mock_table = MagicMock()
    mock_table.update.return_value = mock_table
    mock_table.eq.return_value = mock_table
    mock_table.execute.return_value = MagicMock()

    mock_sb = MagicMock()
    mock_sb.table.return_value = mock_table

    mock_self = MagicMock()
    mock_self.request.id = "celery-task-id"
    mock_self.request.retries = 0

    with (
        patch("tasks.ingestion.Redis"),
        patch("tasks.ingestion.celery_app"),
        patch("r2.get_file", new_callable=AsyncMock, return_value="/tmp/test.docx"),
        patch("ingestion_workflow.IngestionPipeline", return_value=mock_pipeline),
        patch("supabase.create_client", return_value=mock_sb),
        patch("os.remove"),
    ):
        import tasks.ingestion
        importlib.reload(tasks.ingestion)

        result = tasks.ingestion.ingest_document(
            mock_self, "doc-100", "user-100", "uploads/test.docx"
        )

    return result, mock_pipeline, mock_table


# -----------------------------------------------------------------------
# Test 25: Celery task calls ingest_document_fast (not legacy)
# -----------------------------------------------------------------------
def test_celery_calls_fast_pipeline():
    """Task must call pipeline.ingest_document_fast(), not ingest_document()."""
    _, mock_pipeline, _ = _run_task()

    mock_pipeline.ingest_document_fast.assert_called_once()


# -----------------------------------------------------------------------
# Test 26: Task sets PROCESSING status before pipeline runs
# -----------------------------------------------------------------------
def test_celery_sets_processing_status():
    """Task must update Supabase with status=PROCESSING before running the pipeline."""
    _, _, mock_table = _run_task()

    update_calls = mock_table.update.call_args_list
    processing_calls = [
        c for c in update_calls
        if c[0] and isinstance(c[0][0], dict) and c[0][0].get("status") == "PROCESSING"
    ]
    assert processing_calls, "Expected Supabase update with status=PROCESSING"


# -----------------------------------------------------------------------
# Test 27: Task sets READY + pageCount on success
# -----------------------------------------------------------------------
def test_celery_sets_ready_on_success():
    """On success, Supabase must be updated with status=READY and correct pageCount."""
    result, _, mock_table = _run_task(_make_pipeline_result(page_count=5))

    assert result["success"] is True
    assert result["page_count"] == 5

    update_calls = mock_table.update.call_args_list
    ready_calls = [
        c for c in update_calls
        if c[0] and isinstance(c[0][0], dict) and c[0][0].get("status") == "READY"
    ]
    assert ready_calls, "Expected Supabase update with status=READY"

    ready_payload = ready_calls[0][0][0]
    assert ready_payload.get("pageCount") == 5, (
        f"Expected pageCount=5 in READY update, got {ready_payload}"
    )
