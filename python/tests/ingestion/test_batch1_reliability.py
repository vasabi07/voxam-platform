"""
Tests for Batch 1 reliability fixes (9 tests).

Covers: Redis failure handling, status updates, Neo4j delete query,
httpx import in describe_image, Celery resilience settings, R2 filename
UUID prefix, ContentBlock MERGE pattern, and error-handler file_path guard.
"""

import inspect
import re
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock, AsyncMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))


# ---------------------------------------------------------------------------
# Helper: patches needed to run the Celery task with all externals mocked.
# The task imports get_file, IngestionPipeline, create_client *locally*
# inside the function body, so we patch them at their source modules.
# ---------------------------------------------------------------------------

def _run_celery_task(pipeline_result, extra_patches=None):
    """Run ingest_document with all external services mocked. Returns (result, mock_table)."""
    mock_table = MagicMock()
    mock_table.update.return_value = mock_table
    mock_table.eq.return_value = mock_table
    mock_table.execute.return_value = MagicMock()

    mock_sb = MagicMock()
    mock_sb.table.return_value = mock_table

    mock_pipeline_instance = MagicMock()
    mock_pipeline_instance.ingest_document_fast.return_value = pipeline_result

    mock_self = MagicMock()
    mock_self.request.id = "task-001"
    mock_self.request.retries = 0

    base_patches = {
        "redis": patch("tasks.ingestion.Redis"),
        "celery": patch("tasks.ingestion.celery_app"),
        "r2": patch("r2.boto3"),  # prevent real boto3
        "get_file": patch("r2.get_file", new_callable=AsyncMock, return_value="/tmp/fake.docx"),
        "pipeline_cls": patch("ingestion_workflow.IngestionPipeline", return_value=mock_pipeline_instance),
        "supabase": patch("supabase.create_client", return_value=mock_sb),
        "os_remove": patch("os.remove"),
    }
    if extra_patches:
        base_patches.update(extra_patches)

    mocks = {}
    for name, p in base_patches.items():
        mocks[name] = p.start()

    try:
        # Re-import to pick up patched modules
        import importlib
        import tasks.ingestion
        importlib.reload(tasks.ingestion)
        result = tasks.ingestion.ingest_document(mock_self, "doc-001", "user-001", "uploads/test.docx")
    finally:
        for p in base_patches.values():
            p.stop()

    return result, mock_table, mock_self


# -----------------------------------------------------------------------
# Test 1: update_progress silently catches Redis failure
# -----------------------------------------------------------------------
def test_update_progress_redis_failure():
    """update_progress() must not raise when Redis is unreachable."""
    with patch("tasks.ingestion.Redis") as MockRedis:
        MockRedis.from_url.side_effect = ConnectionError("Redis down")

        from tasks.ingestion import update_progress

        # Should NOT raise
        update_progress("task-123", 50, "processing", "halfway there")


# -----------------------------------------------------------------------
# Test 2: READY status set even when page_count == 0
# -----------------------------------------------------------------------
def test_ready_status_set_when_page_count_zero():
    """Document status must be set to READY regardless of page_count."""
    pipeline_result = {
        "content_blocks": 5, "chapters": 1, "sections": 2, "questions": 0,
        "images_extracted": 0, "images_uploaded": 0, "images_matched": 0,
        "page_count": 0, "skipped_empty_blocks": 0, "orphan_chunks": 0,
        "image_description_failures": 0, "elapsed_seconds": 1.0, "title": "test",
    }
    result, mock_table, _ = _run_celery_task(pipeline_result)

    assert result["success"] is True

    update_calls = mock_table.update.call_args_list
    ready_call = [c for c in update_calls if "READY" in str(c)]
    assert ready_call, "Expected Supabase update with status=READY"


# -----------------------------------------------------------------------
# Test 3: Credits NOT deducted when page_count == 0
# -----------------------------------------------------------------------
def test_credits_not_deducted_when_page_count_zero():
    """deduct_pages must NOT be called when page_count is 0."""
    mock_deduct = MagicMock()
    mock_credits_module = MagicMock(deduct_pages=mock_deduct)

    pipeline_result = {
        "content_blocks": 3, "chapters": 1, "sections": 1, "questions": 0,
        "images_extracted": 0, "images_uploaded": 0, "images_matched": 0,
        "page_count": 0, "skipped_empty_blocks": 0, "orphan_chunks": 0,
        "image_description_failures": 0, "elapsed_seconds": 0.5, "title": "test",
    }

    with patch.dict("sys.modules", {"credits": mock_credits_module}):
        _run_celery_task(pipeline_result)

    mock_deduct.assert_not_called()


# -----------------------------------------------------------------------
# Test 4: Neo4j delete query contains required relationship types
# -----------------------------------------------------------------------
def test_neo4j_delete_correct_relationships():
    """Delete endpoint's Cypher must reference all relationship types + DETACH DELETE."""
    from routers.documents import delete_document

    source = inspect.getsource(delete_document)
    for token in ["HAS_CONTENT_BLOCK", "HAS_QUESTIONS", "HAS_CHAPTER", "HAS_SECTION", "DETACH DELETE"]:
        assert token in source, f"Delete endpoint missing '{token}' in Cypher query"


# -----------------------------------------------------------------------
# Test 5: describe_image goes through the google-genai SDK wrapper
# -----------------------------------------------------------------------
def test_describe_image_uses_gemini_sdk():
    """describe_image() returns the model text via _get_gemini_model()."""
    from io import BytesIO
    from PIL import Image
    import ingestion_workflow

    buf = BytesIO()
    Image.new("RGB", (4, 4), "white").save(buf, format="PNG")

    fake_model = MagicMock()
    fake_model.generate_content.return_value = MagicMock(text="A diagram of a cell")

    with patch.object(ingestion_workflow, "_get_gemini_model", return_value=fake_model):
        result = ingestion_workflow.describe_image(buf.getvalue())

    assert result == "A diagram of a cell"
    fake_model.generate_content.assert_called_once()


def test_gemini_wrapper_calls_genai_client():
    """_GeminiModel forwards to client.models.generate_content with the model name."""
    from ingestion_workflow import _GeminiModel

    client = MagicMock()
    _GeminiModel(client, "gemini-test").generate_content(["prompt"])
    client.models.generate_content.assert_called_once_with(model="gemini-test", contents=["prompt"])


# -----------------------------------------------------------------------
# Test 6: Celery resilience settings
# -----------------------------------------------------------------------
def test_celery_resilience_settings():
    """celery_app must have task_acks_late, task_reject_on_worker_lost, worker_max_memory_per_child."""
    from celery_app import celery_app

    conf = celery_app.conf
    assert conf.task_acks_late is True, "task_acks_late must be True"
    assert conf.task_reject_on_worker_lost is True, "task_reject_on_worker_lost must be True"
    assert conf.worker_max_memory_per_child == 500000, "worker_max_memory_per_child must be 500000"


# -----------------------------------------------------------------------
# Test 7: R2 filename has UUID prefix
# -----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_r2_filename_has_uuid():
    """get_file() output path must contain a 32-char hex UUID prefix."""
    mock_session = MagicMock()
    mock_r2_client = MagicMock()
    mock_session.client.return_value = mock_r2_client
    mock_r2_client.generate_presigned_url.return_value = "https://fake.r2.dev/signed"

    mock_http_response = MagicMock()
    mock_http_response.status_code = 200
    mock_http_response.content = b"fake pdf content"

    with (
        patch("r2.boto3.session.Session", return_value=mock_session),
        patch("r2.httpx.AsyncClient") as MockClient,
        patch("r2.os.makedirs"),
        patch("builtins.open", MagicMock()),
        patch.dict("os.environ", {
            "R2_ENDPOINT": "https://fake.r2.dev",
            "R2_ACCESS_KEY_ID": "key",
            "R2_SECRET_ACCESS_KEY": "secret",
            "R2_BUCKET": "bucket",
        }),
    ):
        mock_client_instance = AsyncMock()
        mock_client_instance.get.return_value = mock_http_response
        MockClient.return_value.__aenter__ = AsyncMock(return_value=mock_client_instance)
        MockClient.return_value.__aexit__ = AsyncMock(return_value=False)

        from r2 import get_file

        result = await get_file("uploads/test.pdf")

    filename = Path(result).name
    assert re.match(r"[0-9a-f]{32}_test\.pdf", filename), (
        f"Expected UUID prefix in filename, got: {filename}"
    )


# -----------------------------------------------------------------------
# Test 8: ContentBlock persist uses MERGE, not CREATE
# -----------------------------------------------------------------------
def test_content_block_persist_uses_merge():
    """_create_content_block must use MERGE, not CREATE for ContentBlock nodes."""
    from ingestion_workflow import IngestionPipeline

    source = inspect.getsource(IngestionPipeline._create_content_block)
    assert "MERGE (cb:ContentBlock" in source or "MERGE (cb:ContentBlock" in source.replace("\n", " "), (
        "_create_content_block should use MERGE, not CREATE"
    )
    assert "CREATE (cb:ContentBlock" not in source, (
        "_create_content_block must not use CREATE for ContentBlock"
    )


# -----------------------------------------------------------------------
# Test 9: Error handler doesn't crash on file_path=None
# -----------------------------------------------------------------------
def test_file_path_guard_in_error_handler():
    """When get_file raises, the error handler must not crash on os.remove(None).

    The except block of ingest_document must guard os.remove with `if file_path:`.
    We verify via source inspection since the task's Celery decorator makes it
    hard to mock self.retry cleanly.
    """
    from tasks.ingestion import ingest_document

    source = inspect.getsource(ingest_document)

    # Find the except block and verify it contains the file_path guard
    # The except block starts with "except Exception as e:" and the guard
    # should be between that and the `raise self.retry` call
    except_idx = source.find("except Exception as e:")
    assert except_idx != -1, "Expected 'except Exception as e:' in ingest_document"

    except_block = source[except_idx:]

    # The error handler should check `if file_path:` before os.remove
    assert "if file_path:" in except_block, (
        "Error handler must check `if file_path:` before calling os.remove"
    )

    # Verify the guard comes before os.remove in the except block
    guard_pos = except_block.find("if file_path:")
    remove_pos = except_block.find("os.remove(file_path)")
    assert guard_pos < remove_pos, (
        "`if file_path:` guard must appear before os.remove(file_path) in except block"
    )
