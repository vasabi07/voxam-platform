"""
Static guard: no function reads a local before assigning it.

Python only raises UnboundLocalError when the line runs, so this bug hides
in rare branches. It did: realtime_exam read `config` in the
interrupted-acknowledgment branch before assigning it further down, and
the turn was silently dropped (fixed 2026-10-21). This walks the core
modules' ASTs and flags any name a function assigns but reads on an
earlier line, ignoring nonlocal/global names, parameters and nested
scopes (functions, lambdas, classes, comprehensions).
"""
import ast
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CORE = sorted(
    [*ROOT.glob("agents/*.py"), *ROOT.glob("services/*.py"), *ROOT.glob("tasks/*.py"), *ROOT.glob("lib/*.py"),
     *ROOT.glob("routers/*.py"), *ROOT.glob("ingest/*.py")]
    + [ROOT / f for f in ("api.py", "qp_agent.py", "mock_qp_agent.py", "retrieval.py",
                         "credits.py", "security.py", "celery_app.py", "ingestion_workflow.py")]
)
NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
          ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _early_reads(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    problems = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        declared: set[str] = set()
        stores: dict[str, list[int]] = {}
        loads: dict[str, list[int]] = {}

        def visit(node):
            for ch in ast.iter_child_nodes(node):
                if isinstance(ch, NESTED):
                    continue
                if isinstance(ch, (ast.Nonlocal, ast.Global)):
                    declared.update(ch.names)
                elif isinstance(ch, ast.Name):
                    (stores if isinstance(ch.ctx, ast.Store) else loads).setdefault(ch.id, []).append(ch.lineno)
                elif isinstance(ch, (ast.Import, ast.ImportFrom)):
                    for alias in ch.names:
                        stores.setdefault((alias.asname or alias.name).split(".")[0], []).append(ch.lineno)
                visit(ch)

        visit(fn)
        a = fn.args
        params = {x.arg for x in a.args + a.kwonlyargs + a.posonlyargs}
        params |= {x.arg for x in (a.vararg, a.kwarg) if x}
        for name, store_lines in stores.items():
            if name in declared or name in params or name not in loads:
                continue
            first = min(store_lines)
            early = [n for n in loads[name] if n < first]
            if early:
                problems.append(f"{path.name}:{min(early)} {fn.name}() reads '{name}' before assigning it at :{first}")
    return problems


@pytest.mark.parametrize("path", CORE, ids=lambda p: str(p.relative_to(ROOT)))
def test_no_read_before_assignment(path):
    assert _early_reads(path) == []
