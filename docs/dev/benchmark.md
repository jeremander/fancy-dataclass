# Benchmarking Guide

(For developers)

For benchmarking performance, we use [pytest-benchmark](https://pytest-benchmark.readthedocs.io/en/latest/) to compare some serialize/deserialize functionality against competing libraries, `marshmallow` and `pydantic`.

To run the benchmarks, do `hatch run bench:bench`.

Additional useful arguments include:

- `--benchmark-disable-gc`: disable garbage collection
- `--benchmark-autosave`: autosave the current run's data to a JSON in `.benchmarks`

With multiple runs saved, you can compare them with `pytest-benchmark compare [RUN1] [RUN2] ...`.

- Typically pass `--between=min` to compare the minimum.
- You can pass `--histogram` to plot histograms.
