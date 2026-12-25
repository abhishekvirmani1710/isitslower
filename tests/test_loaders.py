import gzip
import json

import pytest

from isitslower import LoadError, load


@pytest.fixture
def write(tmp_path):
    def _write(text, name="f"):
        path = tmp_path / name
        path.write_text(text, encoding="utf-8")
        return str(path)
    return _write


def test_plain_numbers(write):
    d = load(write("1.5\n2\n\n3\n"))
    assert list(d.values["all"]) == [1.5, 2, 3]


def test_jmeter_failures_count_but_are_not_timed(write):
    d = load(write("timeStamp,elapsed,label,success\n1,100,Home,true\n2,3,Home,false\n"))
    assert d.format == "jmeter" and d.unit == "ms"
    assert list(d.values["Home"]) == [100] and d.outcomes("Home") == (1, 2)


def test_k6_csv(write):
    d = load(write(
        "metric_name,timestamp,metric_value,check,expected_response,name,status\n"
        "http_reqs,1,1,,true,/a,200\n"
        "http_req_duration,1,12.5,,true,/a,200\n"
        "http_req_failed,1,0,,true,/a,200\n"
        "http_req_duration,1,1.0,,false,/a,500\n"
        "http_req_failed,1,1,,false,/a,500\n"))
    assert list(d.values["/a"]) == [12.5] and d.outcomes("/a") == (1, 2)


def test_k6_json_and_gzip(tmp_path):
    lines = [
        {"type": "Metric", "data": {"type": "trend"}, "metric": "http_req_duration"},
        {"type": "Point", "metric": "http_req_duration",
         "data": {"time": "t", "value": 9.5, "tags": {"name": "/a", "status": "200"}}},
        {"type": "Point", "metric": "http_req_failed",
         "data": {"time": "t", "value": 0, "tags": {"name": "/a"}}},
        {"type": "Point", "metric": "vus", "data": {"time": "t", "value": 1, "tags": None}},
    ]
    path = tmp_path / "r.gz"
    with gzip.open(path, "wt") as handle:
        handle.write("\n".join(map(json.dumps, lines)))
    d = load(str(path))
    assert list(d.values["/a"]) == [9.5] and d.outcomes("/a") == (0, 1)


def test_hyperfine(write):
    d = load(write(json.dumps({"results": [{"command": "ls", "times": [0.1, 0.2]}]}, indent=2)))
    assert list(d.values["ls"]) == [0.1, 0.2] and d.unit == "s"


def test_hyperfine_2(write):
    # Structure copied from a file written by hyperfine 2.0.0.
    def run(seconds):
        return {"time_wall_clock": {"value": seconds, "unit": "second"},
                "memory_peak_resident": {"value": 3534848.0, "unit": "byte"}, "exit_code": 0}
    document = {"schema_version": 2, "primary_metric": "time_wall_clock",
                "results": [{"command": "ls", "measurements": [run(0.1), run(0.2)]}]}
    d = load(write(json.dumps(document, indent=2)))
    assert list(d.values["ls"]) == [0.1, 0.2] and d.unit == "s"


def test_csv_column_options(write):
    path = write("svc;took\na;5\nb;6\n")
    with pytest.raises(LoadError, match="--value"):
        load(path)
    assert load(path, value="took", group="svc").names() == ["a", "b"]
    with pytest.raises(LoadError, match="nope"):
        load(path, value="nope")


def test_json_lines_nested_and_bad_rows(write):
    d = load(write('{"http":{"ms":5},"route":"/a"}\nbroken\n{"http":{},"route":"/a"}\n'),
             value="http.ms")
    assert list(d.values["/a"]) == [5] and d.skipped == 2


def test_json_array(write):
    assert list(load(write("[1, 2.5]")).values["all"]) == [1, 2.5]


def test_byte_order_mark_from_excel(write):
    assert load(write("\ufeffelapsed\n5\n")).names() == ["all"]


def test_nan_and_text_are_skipped(write):
    d = load(write("elapsed\n5\nNaN\ninf\nabc\n"))
    assert list(d.values["all"]) == [5] and d.skipped == 3


@pytest.mark.parametrize("text", ["", "\n\n", "<testResults/>", "{oops", "elapsed\n"])
def test_unusable_files_give_clear_errors(write, text):
    with pytest.raises(LoadError):
        load(write(text))


def test_missing_and_corrupt_files(tmp_path):
    with pytest.raises(LoadError):
        load(str(tmp_path / "missing"))
    bad = tmp_path / "bad.gz"
    bad.write_bytes(gzip.compress(b"1\n2\n" * 500)[:-12])
    with pytest.raises(LoadError):
        load(str(bad))
