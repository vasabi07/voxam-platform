"""
Text2Cypher safety gate in agents/chat_tools.query_structure.

The LLM writes Cypher from a user's question, so a prompt-injected message
can ask for writes. The gate rejects mutating clauses (whole-word match)
and the query runs in a read transaction. No network: LLM and driver are
stubbed.
"""
from unittest.mock import MagicMock, patch

import pytest

from agents import chat_tools as ct

SCOPE = "MATCH (u:User {id: $user_id})-[:UPLOADED]->(d:Document)"
CONFIG = {"configurable": {"user_id": "u1", "doc_id": None}}


@pytest.mark.parametrize("cypher,blocked", [
    (f"{SCOPE} RETURN d.title", False),
    (f"{SCOPE} CREATE(x:Evil) RETURN x", True),
    (f"{SCOPE} SET\nd.title = 'pwned'", True),
    (f"{SCOPE} DETACH DELETE d", True),
    (f"{SCOPE} CALL dbms.components() YIELD name RETURN name", True),
    (f"{SCOPE} WHERE d.title CONTAINS 'settings' RETURN d", False),
])
def test_forbidden_regex(cypher, blocked):
    assert bool(ct._FORBIDDEN_CYPHER.search(cypher)) is blocked


def _run(cypher: str):
    driver = MagicMock()
    session = driver.session.return_value.__enter__.return_value
    session.execute_read.return_value = [{"title": "Ch 1"}]
    llm = MagicMock()
    llm.invoke.return_value = MagicMock(content=cypher)
    with patch.object(ct, "cypher_llm", llm), \
         patch.object(ct, "get_neo4j_driver", return_value=driver), \
         patch.object(ct, "fallback_structure_query", return_value="FALLBACK") as fallback:
        out = ct.query_structure.func("list chapters", CONFIG)
    return out, session, fallback


def test_write_query_falls_back_without_executing():
    out, session, fallback = _run(f"{SCOPE} CREATE(x:Evil) RETURN x")
    assert out == "FALLBACK"
    fallback.assert_called_once()
    session.run.assert_not_called()
    session.execute_read.assert_not_called()


def test_safe_query_runs_in_read_transaction():
    out, session, fallback = _run(f"{SCOPE} RETURN d.title AS title")
    fallback.assert_not_called()
    session.execute_read.assert_called_once()
    session.run.assert_not_called()
