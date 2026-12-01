"""Pure metric functions for the chat evals. No I/O, no model calls, so they are unit-tested.

Vocabulary used throughout:
- A *ranking* is a list of block ids, best first.
- *Relevance* is a dict {block_id: grade}. Grade 2 = the block contains a gold page,
  1 = the block is next to one (partly useful), 0 or missing = not relevant.
- "Relevant" for the binary metrics means grade >= 1 unless `min_grade` says otherwise.
"""

from __future__ import annotations

import math
import random
from typing import Dict, Iterable, List, Sequence


def _relevant(rel: Dict[str, int], min_grade: int) -> set:
    return {b for b, g in rel.items() if g >= min_grade}


def hit_at_k(ranking: Sequence[str], rel: Dict[str, int], k: int, min_grade: int = 2) -> float:
    """1.0 if any of the top k is relevant, else 0.0. (Called 'hit rate' or 'success@k'.)"""
    relevant = _relevant(rel, min_grade)
    return 1.0 if any(b in relevant for b in ranking[:k]) else 0.0


def recall_at_k(ranking: Sequence[str], rel: Dict[str, int], k: int, min_grade: int = 2) -> float:
    """Share of the relevant blocks that appear in the top k."""
    relevant = _relevant(rel, min_grade)
    if not relevant:
        return 0.0
    return len(relevant.intersection(ranking[:k])) / len(relevant)


def precision_at_k(ranking: Sequence[str], rel: Dict[str, int], k: int, min_grade: int = 2) -> float:
    """Share of the top k that is relevant. Divides by k even if fewer were returned."""
    relevant = _relevant(rel, min_grade)
    top = ranking[:k]
    return sum(1 for b in top if b in relevant) / k if k else 0.0


def reciprocal_rank(ranking: Sequence[str], rel: Dict[str, int], min_grade: int = 2) -> float:
    """1 / rank of the first relevant block (0 if none). Averaged over queries it is MRR."""
    relevant = _relevant(rel, min_grade)
    for i, b in enumerate(ranking, start=1):
        if b in relevant:
            return 1.0 / i
    return 0.0


def average_precision(ranking: Sequence[str], rel: Dict[str, int], min_grade: int = 2) -> float:
    """Mean of precision@i taken at every rank i where a relevant block appears.
    Averaged over queries it is MAP."""
    relevant = _relevant(rel, min_grade)
    if not relevant:
        return 0.0
    found, total = 0, 0.0
    for i, b in enumerate(ranking, start=1):
        if b in relevant:
            found += 1
            total += found / i
    return total / len(relevant)


def dcg(grades: Iterable[int]) -> float:
    """Discounted cumulative gain with the 2^grade - 1 gain: sum (2^g - 1) / log2(rank + 1)."""
    return sum((2 ** g - 1) / math.log2(i + 1) for i, g in enumerate(grades, start=1))


def ndcg_at_k(ranking: Sequence[str], rel: Dict[str, int], k: int) -> float:
    """DCG of the top k divided by the best possible DCG (all grade-2 blocks first, then grade-1).
    The ideal list comes from `rel`, which must cover every block in the document, so the score is
    1.0 only when the ranking is as good as any ranking could be."""
    got = dcg(rel.get(b, 0) for b in ranking[:k])
    ideal = dcg(sorted(rel.values(), reverse=True)[:k])
    return got / ideal if ideal > 0 else 0.0


def page_coverage(returned_pages: Iterable[tuple], gold_pages: Iterable[int]) -> float:
    """Share of the gold pages that fall inside any returned (page, page_end) range."""
    gold = set(gold_pages)
    if not gold:
        return 0.0
    covered = set()
    for page, end in returned_pages:
        if page is None:
            continue
        end = end if end is not None else page
        covered.update(g for g in gold if page <= g <= end)
    return len(covered) / len(gold)


def percentile(values: Sequence[float], p: float) -> float:
    """Linear-interpolated percentile, p in [0, 100]. Same as numpy's default."""
    if not values:
        return float("nan")
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * p / 100.0
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def bootstrap_ci(values: Sequence[float], n_boot: int = 2000, alpha: float = 0.05, seed: int = 7) -> tuple:
    """Percentile bootstrap confidence interval for the mean. Returns (mean, low, high)."""
    if not values:
        return (float("nan"),) * 3
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot))
    return (sum(values) / n, means[int(alpha / 2 * n_boot)], means[int((1 - alpha / 2) * n_boot) - 1])


def auc(positive_scores: Sequence[float], negative_scores: Sequence[float]) -> float:
    """Probability that a random positive scores higher than a random negative (ties count half).
    Used to ask: does the top retrieval score separate answerable from not-covered questions?"""
    if not positive_scores or not negative_scores:
        return float("nan")
    wins = 0.0
    for p in positive_scores:
        for n in negative_scores:
            wins += 1.0 if p > n else 0.5 if p == n else 0.0
    return wins / (len(positive_scores) * len(negative_scores))
