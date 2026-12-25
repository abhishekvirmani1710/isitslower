# Contributing

Bug reports and pull requests are welcome. Support for another file format is a good first contribution: see `src/isitslower/loaders.py`.

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```

- Please add a test for every fix or feature.
- The tool has no runtime dependencies, and we want to keep it that way.
- If you change the statistics, run `python scripts/false_alarms.py` before and after, and include both tables in the pull request.
