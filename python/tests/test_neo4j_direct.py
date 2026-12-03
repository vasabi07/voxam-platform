"""The Neo4j driver connects straight to Aura's single address instead of refreshing a 10 s routing table. No network."""
from unittest.mock import MagicMock

import pytest

import ingestion_workflow as iw

AUTH = ("neo4j", "pw")
ROUTING = "neo4j+s://abc123.databases.neo4j.io"


def _fake_graphdb(monkeypatch, servers):
    session = MagicMock()
    session.run.return_value.data.return_value = [{"servers": servers, "ttl": 10}]
    driver = MagicMock()
    driver.session.return_value.__enter__.return_value = session
    monkeypatch.setattr(iw.GraphDatabase, "driver", MagicMock(return_value=driver))
    return driver


def test_one_address_for_every_role_connects_directly(monkeypatch):
    monkeypatch.setenv("NEO4J_DIRECT", "1")
    addr = "proxy-1.example.neo4j.io:7687"
    driver = _fake_graphdb(monkeypatch, [{"role": r, "addresses": [addr]} for r in ("WRITE", "READ", "ROUTE")])
    assert iw._direct_uri_for(ROUTING, AUTH) == f"bolt+s://{addr}"
    driver.close.assert_called_once()          # the probe connection is closed


def test_several_servers_keep_routing(monkeypatch):
    monkeypatch.setenv("NEO4J_DIRECT", "1")
    _fake_graphdb(monkeypatch, [{"role": "WRITE", "addresses": ["a:7687"]}, {"role": "READ", "addresses": ["b:7687", "c:7687"]}])
    assert iw._direct_uri_for(ROUTING, AUTH) is None


@pytest.mark.parametrize("uri", ["bolt://localhost:7687", "neo4j://localhost:7687", "", None])
def test_other_uris_are_left_alone(monkeypatch, uri):
    monkeypatch.setenv("NEO4J_DIRECT", "1")
    _fake_graphdb(monkeypatch, [])
    assert iw._direct_uri_for(uri, AUTH) is None


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("NEO4J_DIRECT", raising=False)
    _fake_graphdb(monkeypatch, [{"role": "WRITE", "addresses": ["a:7687"]}])
    assert iw._direct_uri_for(ROUTING, AUTH) is None


def test_failure_to_read_the_table_falls_back_to_routing(monkeypatch):
    monkeypatch.setenv("NEO4J_DIRECT", "1")
    monkeypatch.setattr(iw.GraphDatabase, "driver", MagicMock(side_effect=RuntimeError("boom")))
    assert iw._direct_uri_for(ROUTING, AUTH) is None


def test_reset_closes_and_clears_the_cached_driver(monkeypatch):
    fake = MagicMock()
    monkeypatch.setattr(iw, "_NEO4J_DRIVER", fake)
    iw.reset_neo4j_driver()
    fake.close.assert_called_once()
    assert iw._NEO4J_DRIVER is None
