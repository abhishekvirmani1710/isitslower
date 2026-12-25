"""Statistics: quantile bootstrap, Fisher's exact test, Benjamini-Hochberg.

Standard library only. docs/how-it-works.md explains the reasoning.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional, Sequence, Tuple

from .loaders import Dataset

# A quantile is only judged when at least this many samples are expected on
# each side of it. Below that, a bootstrap interval for a tail is misleading.
MIN_TAIL_SAMPLES = 5


class Verdict(str, Enum):
    REGRESSION = "REGRESSION"
    IMPROVED = "IMPROVED"
    OK = "OK"
    INCONCLUSIVE = "INCONCLUSIVE"


@dataclass
class Result:
    group: str
    metric: str  # "p50", "p95", ... or "errors"
    before: float
    after: float
    n_before: int
    n_after: int
    verdict: Verdict = Verdict.INCONCLUSIVE
    # Relative change for quantiles (0.10 is +10%), absolute for error rates.
    change: Optional[float] = None
    ci_low: Optional[float] = None
    ci_high: Optional[float] = None
    p_value: Optional[float] = None
    p_adjusted: Optional[float] = None
    note: str = ""


def quantile(ordered: Sequence[float], q: float) -> float:
    """Linearly interpolated quantile of already sorted data."""
    pos = (len(ordered) - 1) * q
    low = math.floor(pos)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def min_samples(q: float) -> int:
    return math.ceil(round(MIN_TAIL_SAMPLES / min(q, 1 - q), 6))


def correlation_factor(series: Sequence[float], cut: float) -> float:
    """How many consecutive samples carry the information of one independent one.

    Slow requests come in bursts, so neighbouring timings repeat each other. This
    compares how much the share of samples above `cut` varies between batches with
    how much it would vary if every sample were independent. 1.0 means no overlap.
    """
    n = len(series)
    size = math.isqrt(n)
    if size < 5 or all(x <= y for x, y in zip(series, series[1:])):
        return 1.0  # too short, or sorted before saving so the order is lost
    flags = [x > cut for x in series]
    share = sum(flags) / n
    if share in (0.0, 1.0):
        return 1.0
    batches = [sum(flags[i:i + size]) / size for i in range(0, n - size + 1, size)]
    mean = sum(batches) / len(batches)
    between = sum((x - mean) ** 2 for x in batches) / (len(batches) - 1)
    return min(max(1.0, between * size / (share * (1 - share))), float(size))


def _bootstrap(ordered: Sequence[float], q: float, n_boot: int, rng: random.Random,
               n_effective: Optional[float] = None) -> List[float]:
    """Bootstrap a quantile without resampling the data.

    The k-th smallest of n uniform draws follows Beta(k, n - k + 1), so one
    beta draw gives the position a resampled quantile would land on. The cost
    does not depend on how many samples there are. Correlated samples are handled
    by drawing as if there were only `n_effective` of them.
    """
    n = len(ordered)
    m = n_effective or n
    k = min(max(q * (m - 1) + 1, 1), m)
    a, b = k, m - k + 1
    beta = rng.betavariate
    return [ordered[min(int(beta(a, b) * n), n - 1)] for _ in range(n_boot)]


def _relative(before: float, after: float) -> float:
    if before == after:
        return 0.0
    if before == 0:
        return math.copysign(math.inf, after)
    return (after - before) / abs(before)


def compare_quantile(
    group: str, a: Sequence[float], b: Sequence[float], q: float,
    n_boot: int, confidence: float, rng: random.Random,
    factors: Tuple[float, float] = (1.0, 1.0),
) -> Result:
    """`a` and `b` must be sorted."""
    before, after = quantile(a, q), quantile(b, q)
    result = Result(group, f"p{q * 100:g}", before, after, len(a), len(b))
    result.change = _relative(before, after)
    need = min_samples(q)
    if min(len(a), len(b)) < need:
        result.note = f"needs at least {need} samples per side"
        return result
    n_a, n_b = len(a) / factors[0], len(b) / factors[1]
    if min(n_a, n_b) < need:
        result.note = "timings come in bursts; use a longer run"
        return result
    pairs = list(zip(_bootstrap(a, q, n_boot, rng, n_a), _bootstrap(b, q, n_boot, rng, n_b)))
    changes = sorted(_relative(x, y) for x, y in pairs)
    tail = (1 - confidence) / 2
    result.ci_low = changes[int(tail * (n_boot - 1))]
    result.ci_high = changes[math.ceil((1 - tail) * (n_boot - 1))]
    # Ties count towards both sides, which is the conservative choice for
    # timings that were rounded to whole milliseconds.
    not_slower = sum(1 for x, y in pairs if y <= x)
    not_faster = sum(1 for x, y in pairs if y >= x)
    result.p_value = min(1.0, 2 * (min(not_slower, not_faster) + 1) / (n_boot + 1))
    return result


def fisher_exact(k1: int, n1: int, k2: int, n2: int) -> float:
    """Two-sided Fisher p-value (twice the smaller tail) for k1/n1 vs k2/n2."""
    total_k, total_n = k1 + k2, n1 + n2
    if total_k == 0 or total_k == total_n:
        return 1.0
    lg = math.lgamma

    def log_comb(n: int, k: int) -> float:
        return lg(n + 1) - lg(k + 1) - lg(n - k + 1)

    base = log_comb(total_n, total_k)
    lo, hi = max(0, total_k - n1), min(total_k, n2)

    def tail(start: int, stop: int, step: int) -> float:
        # Walk outwards from the observed count until terms stop mattering.
        total = 0.0
        for k in range(start, stop, step):
            term = math.exp(log_comb(n2, k) + log_comb(n1, total_k - k) - base)
            total += term
            if term < total * 1e-12:
                break
        return total

    expected = total_k * n2 / total_n
    # Sum only the tail pointing away from the mean: terms shrink along it.
    p = tail(k2, hi + 1, 1) if k2 >= expected else tail(k2, lo - 1, -1)
    return min(1.0, 2 * p)


def _wilson(k: int, n: int, z: float) -> Tuple[float, float]:
    p = k / n
    denom = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, mid - half), min(1.0, mid + half)


def compare_errors(
    group: str, bad_a: int, n_a: int, bad_b: int, n_b: int, confidence: float
) -> Result:
    from statistics import NormalDist

    ra, rb = bad_a / n_a, bad_b / n_b
    z = NormalDist().inv_cdf(0.5 + confidence / 2)
    (la, ua), (lb, ub) = _wilson(bad_a, n_a, z), _wilson(bad_b, n_b, z)
    diff = rb - ra
    # Newcombe's interval for a difference of proportions.
    low = diff - math.sqrt((rb - lb) ** 2 + (ua - ra) ** 2)
    high = diff + math.sqrt((ub - rb) ** 2 + (ra - la) ** 2)
    return Result(
        group, "errors", ra, rb, n_a, n_b, change=diff, ci_low=low, ci_high=high,
        p_value=fisher_exact(bad_a, n_a, bad_b, n_b),
    )


def benjamini_hochberg(p_values: Sequence[float]) -> List[float]:
    m = len(p_values)
    order = sorted(range(m), key=lambda i: p_values[i], reverse=True)
    adjusted = [0.0] * m
    running = 1.0
    for rank, i in enumerate(order):
        running = min(running, p_values[i] * m / (m - rank))
        adjusted[i] = running
    return adjusted


def _judge(r: Result, threshold: float, alpha: float, higher_is_better: bool) -> None:
    if r.p_adjusted is None:
        return
    # Orient so that positive always means worse.
    flip = higher_is_better and r.metric != "errors"
    worse = -r.change if flip else r.change
    low, high = (-r.ci_high, -r.ci_low) if flip else (r.ci_low, r.ci_high)
    significant = r.p_adjusted < alpha
    if significant and worse >= threshold:
        r.verdict = Verdict.REGRESSION
    elif significant and worse <= -threshold:
        r.verdict = Verdict.IMPROVED
    elif high < threshold:
        r.verdict = Verdict.OK
    else:
        r.verdict = Verdict.INCONCLUSIVE
        half = (high - low) / 2
        factor = (half / threshold) ** 2 if threshold > 0 else 0.0
        if math.isfinite(factor) and factor > 1.1:
            r.note = f"too noisy; try about {math.ceil(factor)}x the samples"
        else:
            r.note = "close to the threshold; collect more samples"


def compare(
    before: Dataset,
    after: Dataset,
    quantiles: Sequence[float] = (0.5, 0.95),
    threshold: float = 0.05,
    error_threshold: float = 0.01,
    confidence: float = 0.95,
    n_boot: int = 10_000,
    higher_is_better: bool = False,
    seed: int = 0,
    independent: bool = False,
) -> List[Result]:
    """Compare every group found in both datasets.

    Values are expected in the order they were measured, which is how bursts are
    detected. Pass `independent=True` to skip that correction.
    """
    rng = random.Random(seed)
    results: List[Result] = []
    for group in before.names():
        if group not in after.names():
            continue
        raw_a, raw_b = before.values.get(group, ()), after.values.get(group, ())
        a, b = sorted(raw_a), sorted(raw_b)
        if a and b:
            for q in quantiles:
                factors = (1.0, 1.0) if independent else (
                    correlation_factor(raw_a, quantile(a, q)),
                    correlation_factor(raw_b, quantile(b, q)))
                results.append(
                    compare_quantile(group, a, b, q, n_boot, confidence, rng, factors))
        (bad_a, n_a), (bad_b, n_b) = before.outcomes(group), after.outcomes(group)
        if n_a and n_b:
            results.append(compare_errors(group, bad_a, n_a, bad_b, n_b, confidence))
    tested = [r for r in results if r.p_value is not None]
    for r, p in zip(tested, benjamini_hochberg([r.p_value for r in tested])):
        r.p_adjusted = p
    for r in results:
        limit = error_threshold if r.metric == "errors" else threshold
        _judge(r, limit, 1 - confidence, higher_is_better)
    return results
