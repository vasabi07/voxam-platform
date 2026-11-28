"""Tests for the pure parts of retrieval.py: Lucene sanitising and RRF fusion.

These need no database. The Neo4j legs themselves are covered by the integration
tests and by the chat-quality evaluation (docs/decisions/0020).
"""

import pytest

from retrieval import (
    DEFAULT_MIN_RRF_SCORE,
    RRF_K,
    fuse_rrf,
    sanitize_keyword_query,
)


def hit(block_id, doc_id="d1"):
    return {"node": {"block_id": block_id}, "doc_id": doc_id, "doc_title": "Doc"}


class TestSanitizeKeywordQuery:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("V/I ratio", "V I ratio"),
            ("page 3/4", "page 3 4"),
            ("resistance [ohm]", "resistance ohm"),
            ("what is (a+b)?", "what is a b"),
            ("ρ = m/(ne²τ)", "ρ = m ne²τ"),
            ("R1/R2 = R3/R4", "R1 R2 = R3 R4"),
            ('say "hello" now', "say hello now"),
            ("foo && bar || baz", "foo bar baz"),
            ("std::vector", "std vector"),
        ],
    )
    def test_special_characters_become_spaces(self, raw, expected):
        assert sanitize_keyword_query(raw) == expected

    def test_boolean_operators_are_searched_as_words(self):
        assert sanitize_keyword_query("cats AND dogs OR birds NOT fish") == "cats and dogs or birds not fish"

    def test_plain_question_is_unchanged(self):
        q = "What is the function of auxin?"
        assert sanitize_keyword_query("What is the function of auxin") == "What is the function of auxin"
        assert sanitize_keyword_query(q) == "What is the function of auxin"

    def test_empty_and_symbol_only_input(self):
        assert sanitize_keyword_query("") == ""
        assert sanitize_keyword_query(None) == ""
        assert sanitize_keyword_query("/ [ ] ( ) ?") == ""


class TestFuseRrf:
    def test_block_found_by_both_legs_ranks_first(self):
        fused = fuse_rrf([hit("a"), hit("b")], [hit("b"), hit("c")])
        assert [h["node"]["block_id"] for h in fused] == ["b", "a", "c"]

    def test_scores_follow_the_rrf_formula(self):
        fused = fuse_rrf([hit("a"), hit("b")], [hit("b")])
        scores = {h["node"]["block_id"]: h["score"] for h in fused}
        assert scores["a"] == pytest.approx(1 / (RRF_K + 1))
        assert scores["b"] == pytest.approx(1 / (RRF_K + 2) + 1 / (RRF_K + 1))

    def test_single_leg_hits_are_kept(self):
        # The old default cut-off (0.018) was above the best possible single-leg score.
        fused = fuse_rrf([hit("only_vec")], [hit("only_kw")])
        assert {h["node"]["block_id"] for h in fused} == {"only_vec", "only_kw"}
        assert max(h["score"] for h in fused) < 0.018
        assert all(h["score"] >= DEFAULT_MIN_RRF_SCORE for h in fused)

    def test_empty_leg_does_not_empty_the_result(self):
        assert [h["node"]["block_id"] for h in fuse_rrf([hit("a")], [])] == ["a"]
        assert [h["node"]["block_id"] for h in fuse_rrf([], [hit("k")])] == ["k"]
        assert fuse_rrf([], []) == []

    def test_ties_keep_vector_order(self):
        fused = fuse_rrf([hit("v1")], [hit("k1")])
        assert [h["node"]["block_id"] for h in fused] == ["v1", "k1"]

    def test_doc_fields_are_carried_through(self):
        fused = fuse_rrf([hit("a", doc_id="docA")], [])
        assert fused[0]["doc_id"] == "docA"
        assert fused[0]["doc_title"] == "Doc"

    def test_inputs_are_not_mutated(self):
        v = [hit("a")]
        fuse_rrf(v, [hit("a")])
        assert "score" not in v[0]


class TestSearchUserBlocks:
    """The two legs, with a fake Neo4j session. Checks what is sent and what survives."""

    @staticmethod
    def _driver(vector_rows, keyword_rows=None, keyword_error=None):
        import retrieval
        from unittest.mock import MagicMock

        calls = []

        def run(query, **params):
            calls.append((query, params))
            if query is retrieval.VECTOR_LEG_QUERY:
                return vector_rows
            if keyword_error is not None:
                raise keyword_error
            return keyword_rows or []

        session = MagicMock()
        session.run.side_effect = run
        driver = MagicMock()
        driver.session.return_value.__enter__ = MagicMock(return_value=session)
        driver.session.return_value.__exit__ = MagicMock(return_value=False)
        return driver, calls

    @staticmethod
    def _row(block_id):
        return {"node": {"block_id": block_id}, "doc_id": "d1", "doc_title": "Doc", "leg_score": 0.7}

    def _search(self, driver, query="what is drift velocity?"):
        import retrieval

        return retrieval._search_user_blocks(
            driver, query, [0.1] * 4, user_id="u1", doc_id="d1", chapter=None, section=None,
            content_type=None, limit=5, min_vector_score=0.6,
        )

    def test_empty_vector_leg_still_returns_keyword_hits(self):
        driver, _ = self._driver([], [self._row("k1")])
        assert [h["node"]["block_id"] for h in self._search(driver)] == ["k1"]

    def test_keyword_leg_failure_degrades_to_vector_only(self):
        driver, _ = self._driver([self._row("v1")], keyword_error=RuntimeError("lucene"))
        assert [h["node"]["block_id"] for h in self._search(driver)] == ["v1"]

    def test_keyword_leg_gets_the_sanitised_question(self):
        import retrieval

        driver, calls = self._driver([self._row("v1")])
        self._search(driver, "V/I ratio [ohm]")
        kw = [p for q, p in calls if q is retrieval.KEYWORD_LEG_QUERY][0]
        assert kw["kw_query"] == "V I ratio ohm"
        assert kw["overfetch"] == retrieval.KEYWORD_OVERFETCH

    def test_symbol_only_question_skips_the_keyword_leg(self):
        import retrieval

        driver, calls = self._driver([self._row("v1")])
        assert [h["node"]["block_id"] for h in self._search(driver, "/ [ ] ?")] == ["v1"]
        assert not any(q is retrieval.KEYWORD_LEG_QUERY for q, _ in calls)

    def test_both_legs_are_scoped_to_the_user_and_document(self):
        driver, calls = self._driver([self._row("v1")], [self._row("k1")])
        self._search(driver)
        assert len(calls) == 2
        for _, params in calls:
            assert params["user_id"] == "u1" and params["doc_id"] == "d1"
            assert params["depth"] == 15  # limit 5 x 3

    def test_result_is_cut_to_the_limit(self):
        rows = [self._row(f"v{i}") for i in range(12)]
        driver, _ = self._driver(rows)
        assert len(self._search(driver)) == 5

    def test_embedding_is_not_carried_into_the_hits(self):
        import retrieval

        assert "embedding: null" in retrieval.VECTOR_LEG_QUERY
        assert "embedding: null" in retrieval.KEYWORD_LEG_QUERY
        row = {"node": {"block_id": "b", "embedding": None, "text_content": "t"}, "doc_id": "d", "doc_title": None, "leg_score": 0.7}
        hit = retrieval._rows_to_hits([row])[0]
        assert "embedding" not in hit["node"] and hit["doc_title"] == "Document"
