"""Unit tests for the chat eval metrics (pure functions, no network)."""

import math

import pytest

from evals.chat import metrics as m

REL = {"a": 2, "b": 1, "c": 0, "d": 2, "e": 0}


def test_hit_recall_precision():
    ranking = ["c", "a", "e", "d"]
    assert m.hit_at_k(ranking, REL, 1) == 0.0
    assert m.hit_at_k(ranking, REL, 2) == 1.0
    assert m.recall_at_k(ranking, REL, 2) == 0.5      # found a of {a, d}
    assert m.recall_at_k(ranking, REL, 4) == 1.0
    assert m.precision_at_k(ranking, REL, 4) == 0.5
    assert m.precision_at_k(["a"], REL, 5) == 0.2     # divides by k, not by what was returned


def test_min_grade_counts_neighbour_blocks():
    assert m.hit_at_k(["b"], REL, 1, min_grade=2) == 0.0
    assert m.hit_at_k(["b"], REL, 1, min_grade=1) == 1.0


def test_reciprocal_rank_and_ap():
    assert m.reciprocal_rank(["c", "e", "d"], REL) == pytest.approx(1 / 3)
    assert m.reciprocal_rank(["c", "e"], REL) == 0.0
    # relevant (grade 2) are a, d. ranking a, c, d -> precision 1/1 at rank 1, 2/3 at rank 3
    assert m.average_precision(["a", "c", "d"], REL) == pytest.approx((1 + 2 / 3) / 2)


def test_ndcg_perfect_and_worst():
    assert m.ndcg_at_k(["a", "d", "b"], REL, 3) == pytest.approx(1.0)
    assert m.ndcg_at_k(["c", "e"], REL, 5) == 0.0
    # a grade-1 block ahead of a grade-2 block scores below the ideal order
    worse = m.ndcg_at_k(["b", "a", "d"], REL, 3)
    assert 0 < worse < 1


def test_ndcg_matches_hand_calculation():
    rel = {"x": 2, "y": 1}
    got = (2 ** 1 - 1) / math.log2(2) + (2 ** 2 - 1) / math.log2(3)   # ranking y, x
    ideal = (2 ** 2 - 1) / math.log2(2) + (2 ** 1 - 1) / math.log2(3)
    assert m.ndcg_at_k(["y", "x"], rel, 2) == pytest.approx(got / ideal)


def test_no_relevant_blocks_gives_zero_not_error():
    assert m.recall_at_k(["a"], {"a": 0}, 5) == 0.0
    assert m.ndcg_at_k(["a"], {"a": 0}, 5) == 0.0
    assert m.average_precision(["a"], {}, ) == 0.0


def test_page_coverage():
    assert m.page_coverage([(3, 5)], [4, 9]) == 0.5
    assert m.page_coverage([(3, None)], [3]) == 1.0
    assert m.page_coverage([(None, None)], [3]) == 0.0
    assert m.page_coverage([], []) == 0.0


def test_percentile_matches_numpy_convention():
    vals = [1, 2, 3, 4, 5]
    assert m.percentile(vals, 50) == 3
    assert m.percentile(vals, 90) == pytest.approx(4.6)
    assert m.percentile([7], 95) == 7
    assert math.isnan(m.percentile([], 50))


def test_bootstrap_ci_brackets_the_mean_and_is_deterministic():
    vals = [1.0] * 40 + [0.0] * 10
    mean, lo, hi = m.bootstrap_ci(vals)
    assert mean == pytest.approx(0.8)
    assert lo < mean < hi
    assert (mean, lo, hi) == m.bootstrap_ci(vals)


def test_auc():
    assert m.auc([0.9, 0.8], [0.1, 0.2]) == 1.0
    assert m.auc([0.1], [0.9]) == 0.0
    assert m.auc([0.5], [0.5]) == 0.5
