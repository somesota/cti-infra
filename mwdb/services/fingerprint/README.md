# karton-fingerprint

Karton service `karton.fingerprint`: for each classified executable, computes imphash, authentihash, richhash,
richpvhash, TLSH and the PE section table, and sends them to MWDB as attributes through the reporter. Static parsing only.

| File | Role |
|---|---|
| `src/` | the tool, an independent project: `fingerprint.py`, its `pyproject.toml`, its [README](src/README.md) |
| `karton_fingerprint.py` | the Karton wrapper: download, call of `fingerprint.run`, attribute mapping |
| `pyproject.toml`, `uv.lock` | the Karton service: `karton-core` and the tool of `src/` as a local dependency; version and hash of every package |
| `tests/test_karton_fingerprint.py` | 5 tests, no network, no sample |

Run the tests with `make test`, from `cti-infra/mwdb`.

A sample larger than `MAX_SAMPLE_MB` megabytes (default 100; `compose.yaml` sets it from `MAX_SAMPLE_MB` in `.env`, 1000) is skipped.
