import math
import random

import pytest

from isitslower import Dataset, Verdict, compare
from isitslower.stats import (_bootstrap, benjamini_hochberg, correlation_factor, fisher_exact,
                              min_samples, quantile)


def dataset(values, name="x", failed=None, total=None):
    d = Dataset()
    for v in values:
        d.add(name, v)
    if total:
        d.counts[name] = [failed, total]
    return d


def sample(n, median=100.0, spread=0.3, seed=1):
    rng = random.Random(seed)
    return [median * rng.lognormvariate(0, spread) for _ in range(n)]


def test_quantile_interpolates():
    assert quantile([1, 2, 3, 4], 0.5) == 2.5
    assert quantile([7], 0.95) == 7


def test_min_samples():
    assert min_samples(0.5) == 10
    assert min_samples(0.95) == 100
    assert min_samples(0.99) == 500


def test_fast_bootstrap_matches_real_resampling():
    data = sorted(sample(300))
    rng = random.Random(5)
    fast = sorted(_bootstrap(data, 0.5, 4000, rng))
    slow = sorted(quantile(sorted(rng.choices(data, k=300)), 0.5) for _ in range(4000))
    for q in (0.025, 0.5, 0.975):
        assert quantile(fast, q) == pytest.approx(quantile(slow, q), rel=0.015)


def test_fisher_known_values():
    # One-sided hypergeometric tail for [[1, 9], [11, 3]] is 0.0013797...
    assert fisher_exact(1, 10, 11, 14) == pytest.approx(2 * 0.001379728, rel=1e-5)
    assert fisher_exact(0, 50, 0, 50) == 1.0
    assert fisher_exact(5, 100, 5, 100) == 1.0
    assert fisher_exact(11, 14, 1, 10) == pytest.approx(fisher_exact(1, 10, 11, 14))
    assert 0 <= fisher_exact(50_000, 1_000_000, 60_000, 1_000_000) < 1e-12


def test_benjamini_hochberg_known_values():
    assert benjamini_hochberg([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.04, 0.04])


def test_clear_regression_and_improvement():
    slow, fast = dataset(sample(2000, 120, seed=2)), dataset(sample(2000, 100))
    assert {r.verdict for r in compare(fast, slow)} == {Verdict.REGRESSION}
    assert {r.verdict for r in compare(slow, fast)} == {Verdict.IMPROVED}


def test_higher_is_better_flips_the_verdict():
    low, high = dataset(sample(2000, 100)), dataset(sample(2000, 120, seed=2))
    assert {r.verdict for r in compare(high, low, higher_is_better=True)} == {Verdict.REGRESSION}


def test_same_distribution_with_plenty_of_data_is_ok():
    a, b = dataset(sample(20000)), dataset(sample(20000, seed=2))
    assert {r.verdict for r in compare(a, b)} == {Verdict.OK}


def test_real_but_tiny_change_is_not_a_regression():
    a, b = dataset(sample(50000, 100, 0.1)), dataset(sample(50000, 101, 0.1, seed=2))
    r = compare(a, b, quantiles=[0.5])[0]
    assert r.p_adjusted < 0.05 and r.verdict is Verdict.OK


def test_too_few_samples_is_inconclusive_not_ok():
    for r in compare(dataset([1, 2, 3]), dataset([10, 20, 30])):
        assert r.verdict is Verdict.INCONCLUSIVE and "samples" in r.note


def test_noisy_data_is_inconclusive():
    r = compare(dataset(sample(40, spread=1)), dataset(sample(40, spread=1, seed=2)),
                quantiles=[0.5])[0]
    assert r.verdict is Verdict.INCONCLUSIVE


def test_zero_baseline():
    r = compare(dataset([0] * 50), dataset([5] * 50), quantiles=[0.5])[0]
    assert math.isinf(r.change) and r.verdict is Verdict.REGRESSION
    r = compare(dataset([0] * 50), dataset([0] * 50), quantiles=[0.5])[0]
    assert r.change == 0 and r.verdict is Verdict.OK


def test_error_rate():
    a = dataset([1] * 100, failed=5, total=2000)
    b = dataset([1] * 100, failed=100, total=2000)
    assert [r.verdict for r in compare(a, b) if r.metric == "errors"] == [Verdict.REGRESSION]


def test_results_are_reproducible():
    a, b = dataset(sample(200)), dataset(sample(200, seed=2))
    assert compare(a, b, seed=3) == compare(a, b, seed=3)


def test_correlation_factor():
    steady = sample(10_000)
    assert correlation_factor(steady, 100) < 1.5
    # Repeating every value five times leaves a fifth of the information.
    repeated = [x for x in steady for _ in range(5)]
    assert correlation_factor(repeated, 100) == pytest.approx(5, rel=0.25)
    assert correlation_factor(sorted(steady), 100) == 1.0
    assert correlation_factor([5.0] * 100, 5) == 1.0


def test_bursts_widen_the_interval():
    a, b = sample(400), sample(400, seed=2)
    burst = [dataset([x for x in s for _ in range(10)]) for s in (a, b)]
    careful = compare(*burst, quantiles=[0.5])[0]
    trusting = compare(*burst, quantiles=[0.5], independent=True)[0]
    assert careful.ci_high - careful.ci_low > 2 * (trusting.ci_high - trusting.ci_low)
