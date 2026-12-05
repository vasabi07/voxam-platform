"""Every curated CLAT prerequisite must become an edge, whatever the ingest order."""
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from clat_prerequisites import compare, curated_pairs, load_section_batches  # noqa: E402

GENERATORS = {
    "clat_content_generator": "clat-ug-legal-reasoning",
    "clat_english_content_generator": "clat-ug-english",
    "clat_lr_content_generator": "clat-ug-logical-reasoning",
    "clat_qt_content_generator": "clat-ug-quantitative-techniques",
}


class FakeGraph:
    """Keeps only what REQUIRES depends on: concept names and the edges."""

    def __init__(self):
        self.concepts, self.edges = set(), set()

    def run(self, query, **params):
        created = 0
        if "MERGE (c:Concept" in query:
            self.concepts.add(params["name"])
        elif "REQUIRES" in query:
            new = {(c, p) for c, p in params["pairs"]
                   if c in self.concepts and p in self.concepts} - self.edges
            self.edges |= new
            created = len(new)
        counters = SimpleNamespace(relationships_created=created)
        return SimpleNamespace(consume=lambda: SimpleNamespace(counters=counters))

    def session(self):
        return self

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("module_name,doc_id", GENERATORS.items())
def test_ingest_creates_every_linkable_pair(monkeypatch, module_name, doc_id, reverse):
    generator = importlib.import_module(module_name)
    graph = FakeGraph()
    monkeypatch.setattr(generator, "get_neo4j_driver", lambda: graph)

    batches = load_section_batches(doc_id)
    for batch in reversed(batches) if reverse else batches:
        generator.persist_to_neo4j(batch, {"blocks": {}, "concepts": {}})

    report = compare(curated_pairs(batches), graph.concepts, graph.edges)
    assert report["missing"] == []
    assert report["extra"] == []
    assert report["present"]


def test_compare_separates_missing_from_unlinkable():
    pairs = [("A", "B"), ("A", "C"), ("A", "Never Taught")]
    report = compare(pairs, {"A", "B", "C"}, {("A", "B")})
    assert report["present"] == [("A", "B")]
    assert report["missing"] == [("A", "C")]
    assert report["unlinkable"] == [("A", "Never Taught")]
