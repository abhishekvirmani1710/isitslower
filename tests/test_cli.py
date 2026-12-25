import json
from pathlib import Path

import pytest

from isitslower.cli import main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
BEFORE, AFTER = str(EXAMPLES / "before.jtl"), str(EXAMPLES / "after.jtl")


def numbers(path, values):
    path.write_text("\n".join(map(str, values)))
    return str(path)


def test_example_fails_with_exit_code_1(capsys):
    assert main([BEFORE, AFTER]) == 1
    out = capsys.readouterr().out
    assert "3 regressions" in out and "\033" not in out


def test_same_file_passes(tmp_path):
    path = numbers(tmp_path / "a", range(1000, 1400))
    assert main([path, path]) == 0


def test_strict_fails_when_inconclusive(tmp_path, capsys):
    path = numbers(tmp_path / "a", [1, 2, 3])
    assert main([path, path]) == 0
    assert "Can't rule it out" in capsys.readouterr().out
    assert main([path, path, "--strict"]) == 1


def test_json_output_is_valid(capsys):
    main([BEFORE, AFTER, "-f", "json"])
    data = json.loads(capsys.readouterr().out)
    assert data["unit"] == "ms" and data["results"][0]["verdict"] == "REGRESSION"


def test_json_has_no_infinity(tmp_path, capsys):
    a, b = numbers(tmp_path / "a", [0] * 50), numbers(tmp_path / "b", [5] * 50)
    main([a, b, "-f", "json"])
    assert "Infinity" not in capsys.readouterr().out


def test_markdown_escapes_pipes(tmp_path, capsys):
    path = tmp_path / "a.csv"
    path.write_text("label,elapsed\n" + "a|b,5\n" * 20)
    main([str(path), str(path), "-f", "markdown"])
    assert "a\\|b" in capsys.readouterr().out


def test_names_cannot_inject_into_reports(tmp_path, capsys):
    path = tmp_path / "a.csv"
    path.write_text("label,elapsed\n" + "\x1b[2J`<img src=x> @someone,5\n" * 20)
    main([str(path), str(path)])
    assert "\x1b" not in capsys.readouterr().out
    main([str(path), str(path), "-f", "markdown"])
    out = capsys.readouterr().out
    assert "\x1b" not in out and "'<img src=x> @someone`" in out


def test_no_common_groups(tmp_path, capsys):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text("label,elapsed\nx,5\n")
    b.write_text("label,elapsed\ny,5\n")
    assert main([str(a), str(b)]) == 2
    assert "no groups in common" in capsys.readouterr().err


def test_hyperfine_different_commands(tmp_path, capsys):
    paths = []
    for name, base in (("old", 1.0), ("new", 2.0)):
        path = tmp_path / name
        times = [base + i / 1000 for i in range(20)]
        path.write_text(json.dumps({"results": [{"command": f"./{name}", "times": times}]}))
        paths.append(str(path))
    assert main([*paths, "-p", "50"]) == 1


@pytest.mark.parametrize("extra", [["-t", "0"], ["-p", "101"], ["--confidence", "100"]])
def test_bad_options(extra):
    with pytest.raises(SystemExit) as err:
        main([BEFORE, AFTER, *extra])
    assert err.value.code == 2


def test_missing_file(capsys):
    assert main(["nope.csv", AFTER]) == 2
    assert "nope.csv" in capsys.readouterr().err
