"""
Every live backend module imports cleanly.

Guards the 2026-10-22 archive move (python/archive/) and any later
cleanup: if something still needed is moved or deleted, this fails at
import instead of at runtime in a rarely used branch. Scripts are excluded
because several do work at import time. Runs under the root conftest's
Redis/RedisSaver mocks and test env vars, so no services are needed.
"""
import importlib
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGES = ("agents", "services", "tasks", "lib", "phone")
TOP_LEVEL = ("api", "celery_app", "credits", "security", "qp_agent", "mock_qp_agent",
             "lp_agent", "retrieval", "ingestion_workflow", "r2", "setup_vector_index")

MODULES = sorted(
    {f"{pkg}.{p.stem}" for pkg in PACKAGES for p in (ROOT / pkg).glob("*.py") if p.stem != "__init__"}
    | set(TOP_LEVEL)
)


def test_archive_not_on_live_path():
    """Nothing outside archive/ should import from it."""
    offenders = []
    for p in ROOT.rglob("*.py"):
        rel = p.relative_to(ROOT)
        if rel.parts[0] in ("archive", ".venv") or "site-packages" in rel.parts:
            continue
        text = p.read_text(errors="ignore")
        if re.search(r"^\s*(from\s+archive[\s.]|import\s+archive\b)", text, re.M):
            offenders.append(str(rel))
    assert offenders == []


@pytest.mark.parametrize("module", MODULES)
def test_module_imports(module):
    importlib.import_module(module)
