# isitslower

[![CI](https://github.com/abhishekvirmani1710/isitslower/actions/workflows/ci.yml/badge.svg)](https://github.com/abhishekvirmani1710/isitslower/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Is version B really slower, or is it just noise?**

You ran the same load test on two versions and p95 went up 8%. Is that a regression, or would it go away if you ran it again? Give `isitslower` both result files and it tells you, for each endpoint.

```console
$ isitslower examples/before.jtl examples/after.jtl
group           metric   before    after  change      95% interval  verdict
--------------------------------------------------------------------------------
POST /login     errors    0.27%    3.60%  +3.3pp  +2.4pp to +4.4pp  REGRESSION
POST /checkout  p50     210.5ms    247ms  +17.3%  +12.5% to +22.9%  REGRESSION
POST /checkout  p95       407ms  464.3ms  +14.1%   +5.7% to +21.5%  REGRESSION
POST /login     p95       153ms    157ms   +2.6%    -0.6% to +8.5%  INCONCLUSIVE  (close to the threshold; collect more samples)
GET /reports    p50     915.5ms    908ms   -0.8%  -26.0% to +29.2%  INCONCLUSIVE  (too noisy; try about 31x the samples)
GET /reports    p95     3,761ms  3,483ms   -7.4%  -44.0% to +38.7%  INCONCLUSIVE  (too noisy; try about 69x the samples)
GET /reports    errors    0.00%    0.00%  +0.0pp  -3.1pp to +3.1pp  INCONCLUSIVE  (too noisy; try about 10x the samples)
GET /search     p50       146ms    118ms  -19.2%  -22.0% to -16.1%  IMPROVED
GET /search     p95       310ms  242.6ms  -21.7%  -25.7% to -16.0%  IMPROVED
GET /products   p50        80ms     78ms   -2.5%    -4.9% to +1.3%  OK
GET /products   p95       145ms    141ms   -2.8%    -7.3% to +2.1%  OK
GET /products   errors    0.07%    0.13%  +0.1pp  -0.3pp to +0.4pp  OK
GET /search     errors    0.67%    0.33%  -0.3pp  -0.9pp to +0.2pp  OK
POST /login     p50        96ms   94.5ms   -1.6%    -4.1% to +1.1%  OK
POST /checkout  errors    0.67%    0.33%  -0.3pp  -0.9pp to +0.2pp  OK

Yes, it got worse: 3 regressions found.
```

## Why not just check for "more than 5% slower"?

Because load tests are noisy. In simulations where **nothing had changed**, with 200 samples per run:

| | False alarms |
|---|---:|
| "p95 went up more than 5%" rule | 32% |
| `isitslower` | 1.3% |

The trade-off is that small tests miss more real slowdowns. When there isn't enough data to decide, the tool says so instead of passing. See [how it works](docs/how-it-works.md) for the full results, including harder cases.

## Install

Needs Python 3.9 or later, and nothing else.

```bash
pip install git+https://github.com/abhishekvirmani1710/isitslower
```

## Use it with your results

The format is detected automatically, and `.gz` files work too.

| Source | How to get the file |
|---|---|
| JMeter | `jmeter -n -t plan.jmx -l before.jtl` |
| k6 | `k6 run --out csv=before.csv script.js` or `--out json=before.json` |
| hyperfine 1 or 2 | `hyperfine --export-json before.json './app'` |
| Any CSV or JSON lines | `isitslower a.csv b.csv --value took_ms --group endpoint` |
| Plain numbers, one per line | `isitslower a.txt b.txt` |

You need individual timings, not a summary: at least 10 per side for p50 and 100 for p95.

Useful options:

```bash
isitslower a.jtl b.jtl --threshold 10         # ignore changes under 10%
isitslower a.jtl b.jtl --percentiles 50,95,99
isitslower a.csv b.csv --higher-is-better     # throughput instead of latency
isitslower a.jtl b.jtl --strict               # "not enough data" also fails
isitslower a.jtl b.jtl --format markdown      # or json
```

## Use it in CI

The exit code is 0 for no regression, 1 for a regression and 2 for unusable input. On GitHub Actions, the report also appears in the job summary:

```yaml
- uses: abhishekvirmani1710/isitslower@v0.1.2
  with:
    before: baseline.jtl
    after: results.jtl
    threshold: 10
```

## Use it from Python

```python
from isitslower import compare, load

for r in compare(load("before.jtl"), load("after.jtl")):
    print(r.group, r.metric, r.verdict.value)
```

## Contributing

Tried it on real results and got a verdict that looks wrong? Please [open an issue](https://github.com/abhishekvirmani1710/isitslower/issues). See [CONTRIBUTING.md](CONTRIBUTING.md) to get set up.

## License

[MIT](LICENSE)
