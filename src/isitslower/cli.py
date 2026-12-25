"""Command line entry point."""

from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

from . import __version__, report
from .loaders import LoadError, load
from .stats import Verdict, compare


def _percent(text: str) -> float:
    try:
        number = float(text.rstrip("%"))
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a percentage") from None
    if not 0 < number < 1000:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number / 100


def _confidence(text: str) -> float:
    number = _percent(text)
    if not 0.5 <= number < 1:
        raise argparse.ArgumentTypeError("must be from 50 up to, but not including, 100")
    return number


def _quantiles(text: str) -> List[float]:
    try:
        numbers = [float(p.strip().lstrip("pP")) / 100 for p in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("use a list such as 50,95,99") from None
    if not all(0 < q < 1 for q in numbers):
        raise argparse.ArgumentTypeError("percentiles must be between 0 and 100")
    return list(dict.fromkeys(numbers))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="isitslower",
        description="Is version B really slower, or is it just noise? Compares two files "
                    "of raw timings: JMeter CSV, k6 CSV/JSON, hyperfine JSON, any CSV or "
                    "JSON lines, or plain numbers.",
        epilog="Exit codes: 0 no regression, 1 regression found (or inconclusive with "
               "--strict), 2 the input could not be used.",
    )
    p.add_argument("before", help="baseline timings ('-' for stdin)")
    p.add_argument("after", help="new timings")
    p.add_argument("-t", "--threshold", type=_percent, default=0.05, metavar="PCT",
                   help="smallest change that matters, in percent (default: 5)")
    p.add_argument("-p", "--percentiles", type=_quantiles, default=[0.5, 0.95], metavar="LIST",
                   help="percentiles to compare (default: 50,95)")
    p.add_argument("--error-threshold", type=_percent, default=0.01, metavar="PP",
                   help="smallest error-rate change that matters, in percentage points "
                        "(default: 1)")
    p.add_argument("--confidence", type=_confidence, default=0.95, metavar="PCT",
                   help="confidence level (default: 95)")
    p.add_argument("--value", metavar="COL", help="column or field holding the timings")
    p.add_argument("--group", metavar="COL", help="column, field or k6 tag to group by")
    p.add_argument("--success", metavar="COL", help="column or field saying if it succeeded")
    p.add_argument("--metric", default="http_req_duration", help="k6 metric to compare")
    p.add_argument("--higher-is-better", action="store_true",
                   help="for throughput-style numbers")
    p.add_argument("--independent", action="store_true",
                   help="skip the correction for bursts, if the file is not in time order")
    p.add_argument("--strict", action="store_true", help="also fail when inconclusive")
    p.add_argument("-f", "--format", choices=("text", "markdown", "json"), default="text")
    p.add_argument("--seed", type=int, default=0, help="random seed (default: 0)")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = parser().parse_args(argv)

    def warn(message: str) -> None:
        print(f"isitslower: {message}", file=sys.stderr)

    if args.before == args.after == "-":
        warn("error: only one input can come from stdin")
        return 2
    try:
        before, after = (load(path, args.value, args.group, args.success, args.metric)
                         for path in (args.before, args.after))
    except LoadError as exc:
        warn(f"error: {exc}")
        return 2

    # hyperfine names groups after the command, which normally differs per version.
    if before.format == after.format == "hyperfine":
        a, b = before.names(), after.names()
        if len(a) == len(b) == 1 and a != b:
            after.values = {a[0]: after.values[b[0]]}

    for path, data in ((args.before, before), (args.after, after)):
        if data.skipped:
            warn(f"warning: {path}: skipped {data.skipped} rows without a usable number")
    if before.unit != after.unit:
        warn("warning: the two files are in different formats; check they use the same unit")
    names_a, names_b = before.names(), after.names()
    for label, only in (("before", [n for n in names_a if n not in set(names_b)]),
                        ("after", [n for n in names_b if n not in set(names_a)])):
        if only:
            more = f" and {len(only) - 5} more" if len(only) > 5 else ""
            shown = ", ".join(map(report.printable, only[:5]))
            warn(f"warning: only in '{label}', not compared: {shown}{more}")

    results = compare(before, after, args.percentiles, args.threshold, args.error_threshold,
                      args.confidence, higher_is_better=args.higher_is_better, seed=args.seed,
                      independent=args.independent)
    if not results:
        warn("error: the two files have no groups in common")
        return 2

    unit = before.unit if before.unit == after.unit else ""
    if args.format == "json":
        print(report.as_json(results, unit, args.confidence))
    elif args.format == "markdown":
        print(report.markdown(results, unit, args.confidence))
    else:
        colour = sys.stdout.isatty() and "NO_COLOR" not in os.environ
        print(report.text(results, unit, args.confidence, colour))

    verdicts = {r.verdict for r in results}
    failed = Verdict.REGRESSION in verdicts or (args.strict and Verdict.INCONCLUSIVE in verdicts)
    return 1 if failed else 0
