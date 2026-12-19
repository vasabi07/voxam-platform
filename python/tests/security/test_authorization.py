"""
Tests for authorization and IDOR prevention in the Python backend.

NOTE: These tests document the current authorization behavior of the API.
Some endpoints lack proper IDOR protection (marked with SECURITY_GAP comments).
"""
import pytest
from unittest.mock import MagicMock, patch, AsyncMock
from fastapi.testclient import TestClient
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))


class TestDocumentOwnership:
    """Tests for document ownership verification."""

    @staticmethod
    def _supabase_returning(rows):
        sb = MagicMock()
        sb.table.return_value.select.return_value.eq.return_value.execute.return_value = MagicMock(data=rows)
        return sb

    def test_delete_document_rejects_other_users_document(self, authenticated_client, test_user_id):
        """DELETE /documents/{id} returns 403 when the caller doesn't own it."""
        sb = self._supabase_returning([{"userId": "someone-else"}])
        with patch("supabase.create_client", return_value=sb), patch("neo4j.GraphDatabase") as mock_gdb:
            response = authenticated_client.delete("/documents/doc-123")
        assert response.status_code == 403
        mock_gdb.driver.assert_not_called()

    def test_delete_document_missing_returns_404(self, authenticated_client):
        sb = self._supabase_returning([])
        with patch("supabase.create_client", return_value=sb):
            response = authenticated_client.delete("/documents/doc-123")
        assert response.status_code == 404

    def test_delete_document_allows_owner(self, authenticated_client, test_user_id):
        sb = self._supabase_returning([{"userId": test_user_id}])
        with patch("supabase.create_client", return_value=sb), \
             patch("neo4j.GraphDatabase") as mock_gdb, \
             patch("boto3.client") as mock_boto:
            session = mock_gdb.driver.return_value.session.return_value.__enter__.return_value
            session.run.return_value.single.return_value = {"deleted_count": 1}
            mock_boto.return_value.list_objects_v2.return_value = {"Contents": []}
            response = authenticated_client.delete("/documents/doc-123")
        assert response.status_code == 200

    def test_retry_document_verifies_ownership(self, authenticated_client, test_user_id):
        """Test that POST /documents/{id}/retry verifies user owns document."""
        # This endpoint DOES check ownership but returns 200 with error, not 403
        with patch("supabase.create_client") as mock_supabase:
            mock_client = MagicMock()
            mock_supabase.return_value = mock_client

            # Document owned by DIFFERENT user
            other_user_id = "other-user-id"
            mock_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
                data={
                    "id": "doc-123",
                    "userId": other_user_id,  # Different user
                    "status": "FAILED",
                    "fileKey": "documents/test.pdf"
                }
            )

            response = authenticated_client.post("/documents/doc-123/retry")

            # Returns 200 with error message (not 403)
            # SECURITY_GAP: Should return 403 status code for IDOR prevention
            assert response.status_code == 200
            data = response.json()
            assert data.get("success") == False
            assert "Unauthorized" in data.get("error", "")

    def test_retry_document_allows_owner(self, authenticated_client, test_user_id):
        """Test that POST /documents/{id}/retry allows document owner."""
        with patch("supabase.create_client") as mock_supabase:
            mock_client = MagicMock()
            mock_supabase.return_value = mock_client

            # Document owned by test user
            mock_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
                data={
                    "id": "doc-123",
                    "userId": test_user_id,
                    "status": "FAILED",
                    "fileKey": "documents/test.pdf"
                }
            )
            mock_client.table.return_value.update.return_value.eq.return_value.execute.return_value = MagicMock()

            with patch("tasks.ingestion.ingest_document") as mock_task:
                mock_task.delay.return_value = MagicMock(id="task-123")

                response = authenticated_client.post("/documents/doc-123/retry")

                assert response.status_code == 200
                data = response.json()
                assert data.get("success") == True


class TestExamReportOwnership:
    """Tests for exam report ownership verification - this endpoint HAS proper protection."""

    def test_exam_report_verifies_ownership_returns_403(self, authenticated_client, test_user_id):
        """Test that GET /exam-report/{id} returns 403 when user doesn't own session."""
        other_user_id = "other-user-id"

        with patch("supabase.create_client") as mock_supabase:
            mock_client = MagicMock()
            mock_supabase.return_value = mock_client

            # Session owned by DIFFERENT user
            mock_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.return_value = MagicMock(
                data={
                    "id": "session-123",
                    "userId": other_user_id,  # Different user
                }
            )

            response = authenticated_client.get("/exam-report/session-123")

            # This endpoint DOES return 403 for IDOR protection
            assert response.status_code == 403

    def test_exam_report_allows_owner(self, authenticated_client, test_user_id):
        """Test that GET /exam-report/{id} allows session owner."""
        with patch("supabase.create_client") as mock_supabase:
            mock_client = MagicMock()
            mock_supabase.return_value = mock_client

            # First call: session ownership check
            # Second call: report fetch
            mock_client.table.return_value.select.return_value.eq.return_value.single.return_value.execute.side_effect = [
                MagicMock(data={"id": "session-123", "userId": test_user_id}),
                MagicMock(data={"id": "report-123", "totalScore": 85})
            ]

            response = authenticated_client.get("/exam-report/session-123")

            assert response.status_code == 200
            data = response.json()
            assert data.get("success") == True


class TestAuthenticationRequired:
    """Tests verifying endpoints require authentication."""

    def test_credits_requires_auth(self, client):
        """Test that GET /credits requires authentication."""
        response = client.get("/credits")
        # HTTPBearer returns 403 for missing auth
        assert response.status_code == 403

    def test_upload_presign_requires_auth(self, client):
        """Test that POST /upload/presign requires authentication."""
        response = client.post("/upload/presign", json={
            "filename": "test.pdf",
            "content_type": "application/pdf"
        })
        assert response.status_code == 403

    def test_ingest_requires_auth(self, client):
        """Test that POST /ingest requires authentication."""
        response = client.post("/ingest", json={
            "file_key": "test.pdf",
            "document_id": "doc-123",
            "page_count": 10
        })
        assert response.status_code == 403

    def test_create_qp_requires_auth(self, client):
        """Test that POST /create-qp requires authentication."""
        response = client.post("/create-qp", json={
            "qp_id": "qp-123",
            "document_id": "doc-123",
            "num_questions": 10,
            "duration": 30,
            "type_of_qp": "exam"
        })
        assert response.status_code == 403

    def test_start_exam_requires_auth(self, client):
        """Test that POST /start-exam-session requires authentication."""
        response = client.post("/start-exam-session", json={
            "qp_id": "qp-123",
            "thread_id": "exam-user-123",
            "session_id": "session-123",
            "mode": "exam",
            "region": "india"
        })
        assert response.status_code == 403

    def test_end_exam_requires_auth(self, client):
        """Test that POST /end-exam requires authentication."""
        response = client.post("/end-exam", json={
            "session_id": "session-123",
            "thread_id": "exam-user-123",
            "qp_id": "qp-123"
        })
        assert response.status_code == 403

    def test_exam_report_requires_auth(self, client):
        """Test that GET /exam-report/{id} requires authentication."""
        response = client.get("/exam-report/session-123")
        assert response.status_code == 403

    def test_topics_requires_auth(self, client):
        """Test that GET /topics requires authentication."""
        response = client.get("/topics?doc_id=doc-123")
        assert response.status_code == 403


class TestAdminEndpoints:
    """POST /admin/trigger-gk-scrape must fail closed."""

    def test_rejects_when_admin_unset(self, authenticated_client, monkeypatch):
        monkeypatch.delenv("ADMIN_USER_ID", raising=False)
        with patch("tasks.gk_scraper.run_daily_gk_scrape") as task:
            response = authenticated_client.post("/admin/trigger-gk-scrape")
        assert response.status_code == 403
        task.delay.assert_not_called()

    def test_rejects_non_admin(self, authenticated_client, monkeypatch):
        monkeypatch.setenv("ADMIN_USER_ID", "someone-else")
        with patch("tasks.gk_scraper.run_daily_gk_scrape") as task:
            response = authenticated_client.post("/admin/trigger-gk-scrape")
        assert response.status_code == 403
        task.delay.assert_not_called()

    def test_allows_admin(self, authenticated_client, test_user_id, monkeypatch):
        monkeypatch.setenv("ADMIN_USER_ID", test_user_id)
        with patch("tasks.gk_scraper.run_daily_gk_scrape") as task:
            task.delay.return_value = MagicMock(id="task-1")
            response = authenticated_client.post("/admin/trigger-gk-scrape")
        assert response.status_code == 200
        assert response.json()["task_id"] == "task-1"


class TestDocumentReadScope:
    """/topics and /create-lp only for owned or system documents."""

    def test_topics_404_for_foreign_document(self, authenticated_client):
        with patch("routers.learn._user_can_read_document", return_value=False), \
             patch("lp_agent.get_available_topics") as topics:
            response = authenticated_client.get("/topics", params={"doc_id": "someone-elses"})
        assert response.status_code == 404
        topics.assert_not_called()

    def test_topics_ok_for_owned_document(self, authenticated_client):
        with patch("routers.learn._user_can_read_document", return_value=True), \
             patch("lp_agent.get_available_topics", return_value=[{"name": "T1"}]):
            response = authenticated_client.get("/topics", params={"doc_id": "mine"})
        assert response.status_code == 200
        assert response.json()["total"] == 1

    def test_create_lp_404_for_foreign_document(self, authenticated_client):
        with patch("routers.learn._user_can_read_document", return_value=False), \
             patch("lp_agent.create_learn_pack") as create:
            response = authenticated_client.post(
                "/create-lp", json={"lp_id": "lp1", "doc_id": "someone-elses", "topics": ["T1"]})
        assert response.status_code == 404
        create.assert_not_called()
