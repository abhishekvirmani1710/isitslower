"""Render results as terminal text, Markdown or JSON."""

from __future__ import annotations

import json
import math
from typing import Dict, List, Optional, Sequence

from .stats import Result, Verdict

COLOURS = {
    Verdict.REGRESSION: "\033[1;31m",
    Verdict.IMPROVED: "\033[32m",
    Verdict.OK: "\033[2m",
    Verdict.INCONCLUSIVE: "\033[33m",
}
ICONS = {
    Verdict.REGRESSION: "🔴",
    Verdict.IMPROVED: "🟢",
    Verdict.OK: "⚪",
    Verdict.INCONCLUSIVE: "🟡",
}
ORDER = [Verdict.REGRESSION, Verdict.INCONCLUSIVE, Verdict.IMPROVED, Verdict.OK]


def headline(results: Sequence[Result]) -> str:
    counts = {v: sum(r.verdict is v for r in results) for v in Verdict}
    if counts[Verdict.REGRESSION]:
        n = counts[Verdict.REGRESSION]
        return f"Yes, it got worse: {n} regression{'s' if n != 1 else ''} found."
    if counts[Verdict.INCONCLUSIVE]:
        return (f"Can't rule it out: {counts[Verdict.INCONCLUSIVE]} of {len(results)} "
                "checks need more data.")
    return "No, nothing got meaningfully worse."


def _value(r: Result, x: float, unit: str) -> str:
    if r.metric == "errors":
        return f"{x * 100:.2f}%"
    return f"{x:.4g}{unit}" if abs(x) < 1000 else f"{x:,.0f}{unit}"


def _change(r: Result, x: Optional[float]) -> str:
    if x is None:
        return "-"
    if math.isinf(x):
        return "+inf" if x > 0 else "-inf"
    suffix = "pp" if r.metric == "errors" else "%"
    return f"{x * 100:+.1f}{suffix}"


def printable(name: str) -> str:
    """Names come from the input file, so drop anything that could drive a terminal."""
    return "".join(c if c.isprintable() else "\ufffd" for c in name)


def _rows(results: Sequence[Result], unit: str) -> List[List[str]]:
    return [[
        printable(r.group), r.metric, _value(r, r.before, unit), _value(r, r.after, unit),
        _change(r, r.change),
        "-" if r.ci_low is None else f"{_change(r, r.ci_low)} to {_change(r, r.ci_high)}",
    ] for r in results]


def _sorted(results: Sequence[Result]) -> List[Result]:
    return sorted(results, key=lambda r: ORDER.index(r.verdict))


def _header(confidence: float) -> List[str]:
    return ["group", "metric", "before", "after", "change", f"{confidence * 100:g}% interval"]


def text(results: Sequence[Result], unit: str = "", confidence: float = 0.95,
         colour: bool = False) -> str:
    results = _sorted(results)
    rows = _rows(results, unit)
    for row in rows:
        if len(row[0]) > 40:
            row[0] = row[0][:39] + "…"
    header = _header(confidence)
    widths = [max(len(row[i]) for row in [header, *rows]) for i in range(len(header))]

    def line(cells: Sequence[str]) -> str:
        return "  ".join(c.ljust(w) if i < 2 else c.rjust(w)
                         for i, (c, w) in enumerate(zip(cells, widths)))

    out = [line(header) + "  verdict", "-" * (sum(widths) + 2 * len(widths) + 12)]
    for r, row in zip(results, rows):
        verdict = r.verdict.value
        if colour:
            verdict = f"{COLOURS[r.verdict]}{verdict}\033[0m"
        out.append(f"{line(row)}  {verdict}" + (f"  ({r.note})" if r.note else ""))
    return "\n".join([*out, "", headline(results)])


def markdown(results: Sequence[Result], unit: str = "", confidence: float = 0.95) -> str:
    results = _sorted(results)
    out = [f"### {headline(results)}", "",
           "| " + " | ".join([*_header(confidence), "verdict"]) + " |",
           "|---|---|---:|---:|---:|---:|---|"]
    for r, row in zip(results, _rows(results, unit)):
        # A code span keeps names from becoming links, images, HTML or @mentions.
        name = row[0].replace("`", "'").replace("|", "\\|")
        cells = [f"`{name}`", *row[1:]]
        note = f" ({r.note})" if r.note else ""
        out.append("| " + " | ".join([*cells, f"{ICONS[r.verdict]} {r.verdict.value}{note}"])
                   + " |")
    return "\n".join(out)


def as_json(results: Sequence[Result], unit: str = "", confidence: float = 0.95) -> str:
    def clean(x: object) -> object:
        return None if isinstance(x, float) and not math.isfinite(x) else x

    items: List[Dict[str, object]] = [
        {k: clean(v.value if isinstance(v, Verdict) else v) for k, v in vars(r).items()}
        for r in _sorted(results)
    ]
    return json.dumps({"summary": headline(results), "unit": unit,
                       "confidence": confidence, "results": items}, indent=2)
