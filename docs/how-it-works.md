# How it works

## The verdict

For each group and percentile, the tool estimates the change, a confidence interval and a p-value.

| Verdict | Meaning |
|---|---|
| REGRESSION | The change is statistically significant and at least as big as the threshold |
| IMPROVED | The same, in the good direction |
| OK | The interval rules out a regression as big as the threshold |
| INCONCLUSIVE | Neither can be shown with this data |

"OK" has to be earned. A test with too little data is reported as inconclusive, not as a pass.

## The methods

**Percentiles.** The interval comes from a bootstrap. The position of a resampled percentile follows a beta distribution, so it can be drawn directly without resampling the data. That keeps large files fast.

**Bursts.** Slow requests tend to arrive together, so 1,000 timings can hold much less information than 1,000 independent ones. The tool compares the variation between batches of consecutive samples with what independent samples would show, and lowers the effective sample count to match. This needs the file to be in time order. Use `--independent` if it is not.

**Error rates.** Fisher's exact test for significance, and Newcombe's interval for the difference. There is no burst correction here yet.

**Many endpoints at once.** Checking 50 endpoints would produce false alarms by chance alone, so p-values are adjusted with the Benjamini-Hochberg procedure.

**Failed requests** count towards the error rate but are left out of the timings. Otherwise a service that starts failing quickly would look like it got faster.

## How often is it wrong?

From `python scripts/false_alarms.py`: 1,000 simulated comparisons per row, with a 5% threshold, checking p50 and p95. In the "none" rows nothing changed, so every flag is a false alarm. In the "20% slower" rows, every flag is a correct catch.

| data | true change | samples | "p95 up more than 5%" rule flags | isitslower flags |
|---|---|---:|---:|---:|
| steady | none | 200 | 31.8% | 1.3% |
| steady | none | 1000 | 13.8% | 1.3% |
| steady | none | 5000 | 1.1% | 0.6% |
| steady | 20% slower | 200 | 89.9% | 74.3% |
| steady | 20% slower | 1000 | 99.7% | 100.0% |
| steady | 20% slower | 5000 | 100.0% | 100.0% |
| drifting | none | 200 | 41.3% | 5.8% |
| drifting | none | 1000 | 30.1% | 3.2% |
| drifting | none | 5000 | 13.8% | 2.8% |
| drifting | 20% slower | 200 | 73.7% | 33.2% |
| drifting | 20% slower | 1000 | 90.6% | 70.9% |
| drifting | 20% slower | 5000 | 99.8% | 100.0% |

The cost of fewer false alarms is that small tests miss more real slowdowns.

## What it cannot do

- It cannot tell *why* the runs differ. If the second run used a busier machine, the slowdown is real but your code did not cause it. Run both versions on the same hardware, and alternate them if you can.
- It compares two runs. To find slow drift across months of history, use a change-point tool such as [Hunter](https://arxiv.org/abs/2301.03034).
- The figures above are simulated with log-normal timings. Real systems can behave differently.
