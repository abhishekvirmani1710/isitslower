"""Regenerate the synthetic JMeter-style files in examples/."""

import csv
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "examples"
# label: (samples, median ms before, after, spread, error rate before, after)
PLAN = {
    "GET /products": (1500, 80, 80, 0.35, 0.002, 0.002),
    "POST /checkout": (1500, 210, 246, 0.40, 0.004, 0.004),
    "GET /search": (1500, 150, 118, 0.45, 0.003, 0.003),
    "POST /login": (1500, 95, 95, 0.30, 0.002, 0.035),
    "GET /reports": (120, 900, 960, 0.80, 0.0, 0.0),
}


def write(name, side, seed):
    rng = random.Random(seed)
    rows = []
    for label, plan in PLAN.items():
        n, median, spread, errors = plan[0], plan[1 + side], plan[3], plan[4 + side]
        for _ in range(n):
            ok = rng.random() >= errors
            ms = median * rng.lognormvariate(0, spread) if ok else rng.uniform(5, 15)
            rows.append([label, round(ms), "200" if ok else "500", str(ok).lower()])
    rng.shuffle(rows)
    with open(HERE / name, "w", newline="", encoding="utf-8") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(["timeStamp", "elapsed", "label", "responseCode", "success"])
        for i, (label, ms, code, ok) in enumerate(rows):
            out.writerow([1700000000000 + i * 50, ms, label, code, ok])


write("before.jtl", 0, 1)
write("after.jtl", 1, 2)
