"""Per-user mastery analytics."""

from fastapi import APIRouter, Depends

from security import verify_token

router = APIRouter(tags=["mastery"])


# ============================================================
# MASTERY / ANALYTICS ENDPOINTS
# ============================================================

@router.get("/mastery/overview")
def mastery_overview(doc_id: str, user: dict = Depends(verify_token)):
    """Overall mastery stats for a document: mastered/learning/weak/unseen counts."""
    try:
        from services.mastery_service import get_mastery_overview
        user_id = user.get("sub")
        data = get_mastery_overview(user_id, doc_id)
        return {"success": True, **data}
    except Exception as e:
        return {"error": f"Failed to fetch mastery overview: {str(e)}"}


@router.get("/mastery/concepts/{doc_id}")
def mastery_concepts(doc_id: str, user: dict = Depends(verify_token)):
    """All concepts for a document with the student's mastery scores."""
    try:
        from services.mastery_service import get_concepts_with_mastery
        user_id = user.get("sub")
        concepts = get_concepts_with_mastery(user_id, doc_id)
        return {"success": True, "concepts": concepts, "total": len(concepts)}
    except Exception as e:
        return {"error": f"Failed to fetch concepts: {str(e)}"}


@router.get("/mastery/suggestions")
def mastery_suggestions(doc_id: str, user: dict = Depends(verify_token)):
    """Study suggestions: prerequisite gaps, decay alerts, weak concepts, unexplored topics."""
    try:
        from services.mastery_service import get_suggestions
        user_id = user.get("sub")
        data = get_suggestions(user_id, doc_id)
        return {"success": True, **data}
    except Exception as e:
        return {"error": f"Failed to fetch suggestions: {str(e)}"}


@router.get("/mastery/mental-map/{doc_id}")
def mastery_mental_map(doc_id: str, user: dict = Depends(verify_token)):
    """Graph data (nodes + edges) for concept visualization."""
    try:
        from services.mastery_service import get_mental_map
        user_id = user.get("sub")
        data = get_mental_map(user_id, doc_id)
        return {"success": True, **data}
    except Exception as e:
        return {"error": f"Failed to fetch mental map: {str(e)}"}


@router.get("/mastery/history")
def mastery_history(doc_id: str, user: dict = Depends(verify_token)):
    """Exam history with concept-level scores for a document."""
    try:
        from services.mastery_service import get_mastery_history
        user_id = user.get("sub")
        history = get_mastery_history(user_id, doc_id)
        return {"success": True, "history": history, "total": len(history)}
    except Exception as e:
        return {"error": f"Failed to fetch mastery history: {str(e)}"}
