"""
api.py spawns the realtime agents with asyncio.create_task(main(**kwargs)).
A kwarg that main() doesn't accept raises TypeError before the agent runs,
so the voice exam never starts. That happened from 2026-05-14 until
2026-10-21 (`product=` was passed but main() didn't take it).

This test reads the actual call sites in api.py and checks every keyword
binds to the target function's signature. No network, no imports of
LiveKit sessions beyond the module itself.
"""
import ast
import inspect
from pathlib import Path

import pytest

API = Path(__file__).resolve().parent.parent / "api.py"

# local alias used in api.py -> (module, function)
ENTRYPOINTS = {
    "start_exam_agent": ("agents.realtime_exam", "main"),
    "start_learn_agent": ("agents.realtime_learn_streaming", "main"),
}


def _call_sites():
    tree = ast.parse(API.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ENTRYPOINTS:
            yield node.func.id, node.lineno, [kw.arg for kw in node.keywords if kw.arg]


SITES = list(_call_sites())


def test_call_sites_found():
    names = {name for name, _, _ in SITES}
    assert names == set(ENTRYPOINTS), f"expected call sites for {set(ENTRYPOINTS)}, found {names}"


@pytest.mark.parametrize("alias,lineno,kwargs", SITES, ids=[f"{a}@api.py:{n}" for a, n, _ in SITES])
def test_kwargs_bind_to_entrypoint(alias, lineno, kwargs):
    import importlib
    module_name, func_name = ENTRYPOINTS[alias]
    func = getattr(importlib.import_module(module_name), func_name)
    params = inspect.signature(func).parameters
    unknown = [k for k in kwargs if k not in params]
    assert not unknown, f"api.py:{lineno} passes {unknown} to {module_name}.{func_name}(), which doesn't accept them"
