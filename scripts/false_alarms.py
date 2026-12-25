"""Measure how often each method cries wolf, and how often it catches a slowdown.

Both sides are drawn from log-normal timings. "steady" samples are independent.
"drifting" samples are correlated in time, as real load tests often are.
"""

import math
import random
from multiprocessing import Pool

from isitslower import Dataset, Verdict, compare
from isitslower.stats import quantile

TRIALS, SPREAD = 1000, 0.5


def draw(rng, n, slowdown, rho):
    out, z = Dataset(), rng.gauss(0, 1)
    for _ in range(n):
        z = rho * z + math.sqrt(1 - rho * rho) * rng.gauss(0, 1)
        out.add("x", 100 * slowdown * math.exp(SPREAD * z))
    return out


def trial(job):
    n, slowdown, rho, seed = job
    rng = random.Random(seed)
    a, b = draw(rng, n, 1, rho), draw(rng, n, slowdown, rho)
    p95 = [quantile(sorted(d.values["x"]), 0.95) for d in (a, b)]
    verdicts = [r.verdict for r in compare(a, b, n_boot=2000, seed=seed)]
    return p95[1] > p95[0] * 1.05, Verdict.REGRESSION in verdicts


if __name__ == "__main__":
    print("| data | true change | samples | p95 up >5% rule flags | isitslower flags |")
    print("|---|---|---:|---:|---:|")
    with Pool() as pool:
        for label, rho in (("steady", 0.0), ("drifting", 0.8)):
            for slowdown in (1.0, 1.2):
                for n in (200, 1000, 5000):
                    jobs = [(n, slowdown, rho, s) for s in range(TRIALS)]
                    rows = pool.map(trial, jobs, chunksize=20)
                    naive, ours = (sum(c) / TRIALS for c in zip(*rows))
                    change = "none" if slowdown == 1 else f"{slowdown - 1:.0%} slower"
                    print(f"| {label} | {change} | {n} | {naive:.1%} | {ours:.1%} |", flush=True)
