"""Read raw timings from the formats people already have."""

from __future__ import annotations

import csv
import gzip
import io
import json
import math
import sys
from array import array
from dataclasses import dataclass, field
from itertools import chain
from typing import Any, Dict, Iterable, Iterator, List, Optional, TextIO, Tuple

VALUE_COLUMNS = (
    "elapsed", "duration", "duration_ms", "latency", "latency_ms", "response_time",
    "response_time_ms", "time_ms", "elapsed_ms", "ms", "seconds", "value",
)
GROUP_COLUMNS = ("label", "name", "endpoint", "route", "operation", "benchmark", "test")
SUCCESS_COLUMNS = ("success", "ok")
TRUE = {"true", "1", "yes", "ok", "pass", "passed"}
FALSE = {"false", "0", "no", "fail", "failed", "error"}
ALL = "all"


class LoadError(Exception):
    """The input could not be understood. The message is shown to the user."""


@dataclass
class Dataset:
    values: Dict[str, array] = field(default_factory=dict)
    counts: Dict[str, List[int]] = field(default_factory=dict)  # group -> [failed, total]
    format: str = ""
    unit: str = ""
    skipped: int = 0

    def add(self, group: str, value: float) -> None:
        self.values.setdefault(group, array("d")).append(value)

    def outcome(self, group: str, ok: bool) -> None:
        entry = self.counts.setdefault(group, [0, 0])
        entry[0] += not ok
        entry[1] += 1

    def outcomes(self, group: str) -> Tuple[int, int]:
        failed, total = self.counts.get(group, (0, 0))
        return failed, total

    def names(self) -> List[str]:
        return list(dict.fromkeys(chain(self.values, self.counts)))


def _number(raw: Any) -> Optional[float]:
    if isinstance(raw, bool) or raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _truth(raw: Any) -> Optional[bool]:
    text = str(raw).strip().lower()
    return True if text in TRUE else False if text in FALSE else None


def _open(path: str) -> TextIO:
    if path == "-":
        return sys.stdin
    raw = open(path, "rb")
    magic = raw.read(2)
    raw.seek(0)
    stream = gzip.GzipFile(fileobj=raw) if magic == b"\x1f\x8b" else raw
    return io.TextIOWrapper(stream, encoding="utf-8-sig", errors="replace", newline="")


def load(
    path: str,
    value: Optional[str] = None,
    group: Optional[str] = None,
    success: Optional[str] = None,
    metric: str = "http_req_duration",
) -> Dataset:
    """Load a file, detecting its format from the content."""
    data = Dataset()
    try:
        with _open(path) as handle:
            first = ""
            for first in handle:
                if first.strip():
                    break
            text = first.strip()
            if not text:
                raise LoadError(f"{path}: file is empty")
            lines = chain([first], handle)
            if text.startswith("<"):
                raise LoadError(
                    f"{path}: looks like XML. For JMeter, save results as CSV "
                    "(jmeter.save.saveservice.output_format=csv)."
                )
            if text.startswith(("{", "[")):
                _load_json(path, text, lines, data, value, group, success, metric)
            elif _number(text) is not None:
                data.format = "numbers"
                for line in lines:
                    if line.strip():
                        _keep(data, ALL, _number(line.strip()), None)
            else:
                _load_csv(path, first, lines, data, value, group, success, metric)
    except (OSError, EOFError) as exc:
        raise LoadError(f"{path}: {getattr(exc, 'strerror', None) or exc}") from exc
    except csv.Error as exc:
        raise LoadError(f"{path}: not readable as CSV ({exc})") from exc
    if not data.values and not data.counts:
        raise LoadError(f"{path}: no usable timings found")
    return data


def _keep(data: Dataset, group: str, value: Optional[float], ok: Optional[bool]) -> None:
    if ok is not None:
        data.outcome(group, ok)
    # Failed requests are counted as errors but left out of the timings.
    # Otherwise a service that starts failing fast would look like it sped up.
    if ok is False:
        return
    if value is None:
        data.skipped += 1
    else:
        data.add(group, value)


def _pick(path: str, columns: List[str], wanted: Optional[str], known: Iterable[str],
          option: str) -> Optional[str]:
    if wanted:
        if wanted not in columns:
            raise LoadError(f"{path}: no column {wanted!r} for {option}. "
                            f"Columns: {', '.join(columns)}")
        return wanted
    lowered = {c.strip().lower(): c for c in reversed(columns)}
    return next((lowered[k] for k in known if k in lowered), None)


def _load_csv(path: str, first: str, lines: Iterator[str], data: Dataset,
              value: Optional[str], group: Optional[str], success: Optional[str],
              metric: str) -> None:
    delimiter = max(",\t;|", key=first.count)
    reader = csv.DictReader(lines, delimiter=delimiter)
    columns = [c for c in (reader.fieldnames or []) if c is not None]
    if "metric_name" in columns and "metric_value" in columns:
        data.format, data.unit = "k6 csv", "ms"
        for row in reader:
            _k6(data, row["metric_name"], row["metric_value"], row, group, metric)
        return
    value_col = _pick(path, columns, value, VALUE_COLUMNS, "--value")
    if value_col is None and len(columns) == 1:
        value_col = columns[0]
    if value_col is None:
        raise LoadError(f"{path}: cannot tell which column holds the timings. "
                        f"Use --value COLUMN. Columns: {', '.join(columns)}")
    group_col = _pick(path, columns, group, GROUP_COLUMNS, "--group")
    ok_col = _pick(path, columns, success, SUCCESS_COLUMNS, "--success")
    is_jmeter = {"timeStamp", "elapsed", "label"} <= set(columns)
    data.format = "jmeter" if is_jmeter else "csv"
    if is_jmeter:
        data.unit = "ms"
    for row in reader:
        name = (row.get(group_col) or "(blank)") if group_col else ALL
        _keep(data, name, _number(row.get(value_col)),
              _truth(row.get(ok_col)) if ok_col else None)


def _k6(data: Dataset, name: str, raw: Any, tags: Dict[str, Any],
        group: Optional[str], metric: str) -> None:
    if name != metric and name != "http_req_failed":
        return
    label = str(tags.get(group or "name") or ALL)
    number = _number(raw)
    if name == "http_req_failed" and name != metric:
        if number is not None:
            data.outcome(label, number == 0)
    elif str(tags.get("expected_response", "")).lower() != "false":
        _keep(data, label, number, None)


def _dig(obj: Any, dotted: str) -> Any:
    if isinstance(obj, dict) and dotted in obj:
        return obj[dotted]
    for part in dotted.split("."):
        if not isinstance(obj, dict):
            return None
        obj = obj.get(part)
    return obj


def _load_json(path: str, text: str, lines: Iterator[str], data: Dataset,
               value: Optional[str], group: Optional[str], success: Optional[str],
               metric: str) -> None:
    records: Iterable[Any]
    try:
        head = json.loads(text)
        line_based = isinstance(head, dict) and "results" not in head
    except ValueError:
        line_based = False
    if line_based:
        records = _json_lines(lines, data)
    else:
        try:
            document = json.loads("".join(lines))
        except ValueError as exc:
            raise LoadError(f"{path}: not valid JSON ({exc})") from exc
        if isinstance(document, dict) and isinstance(document.get("results"), list):
            _hyperfine(document, data)
            return
        records = document if isinstance(document, list) else [document]

    data.format = "json"
    value_key = value
    group_key = group
    ok_key = success
    for record in records:
        if not isinstance(record, dict):
            _keep(data, ALL, _number(record), None)
            continue
        if record.get("type") in ("Point", "Metric") and "metric" in record:
            data.format, data.unit = "k6 json", "ms"
            if record["type"] == "Point":
                point = record.get("data") or {}
                _k6(data, record["metric"], point.get("value"), point.get("tags") or {},
                    group, metric)
            continue
        keys = list(record)
        if value_key is None:
            value_key = _pick(path, keys, None, VALUE_COLUMNS, "--value")
            if value_key is None:
                raise LoadError(f"{path}: cannot tell which field holds the timings. "
                                f"Use --value FIELD. Fields: {', '.join(keys)}")
        group_key = group_key or _pick(path, keys, None, GROUP_COLUMNS, "--group")
        ok_key = ok_key or _pick(path, keys, None, SUCCESS_COLUMNS, "--success")
        name = _dig(record, group_key) if group_key else ALL
        _keep(data, "(blank)" if name in (None, "") else str(name),
              _number(_dig(record, value_key)),
              _truth(_dig(record, ok_key)) if ok_key else None)


def _json_lines(lines: Iterator[str], data: Dataset) -> Iterator[Any]:
    for line in lines:
        if line.strip():
            try:
                yield json.loads(line)
            except ValueError:
                data.skipped += 1


def _hyperfine(document: Dict[str, Any], data: Dataset) -> None:
    data.format, data.unit = "hyperfine", "s"
    main = document.get("primary_metric") or "time_wall_clock"
    for entry in document["results"]:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("command", ALL))
        for item in entry.get("times") or []:  # hyperfine 1
            _keep(data, name, _number(item), None)
        for run in entry.get("measurements") or []:  # hyperfine 2
            measured = run.get(main) if isinstance(run, dict) else None
            if not isinstance(measured, dict):
                measured = {}
            unit = measured.get("unit", "second")
            data.unit = "s" if unit == "second" else f" {unit}"
            _keep(data, name, _number(measured.get("value")), None)
