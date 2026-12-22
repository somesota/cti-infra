# karton-yara

Karton service `karton.yara`: scans runnable, dump, document and script samples with one compiled rules file and sends
the matches to MWDB as the `yara_matches` attribute. A match is a hypothesis, never proof of a family. No tag, no comment.

| File | Role |
|---|---|
| `src/` | the tool, an independent project: `yara_classifier.py`, its `pyproject.toml`, its [README](src/README.md) |
| `karton_yara.py` | the Karton wrapper: download, watchdog around the scan, attribute mapping |
| `pyproject.toml`, `uv.lock` | the Karton service: `karton-core` and the tool of `src/` as a local dependency; version and hash of every package |
| `tests/test_karton_yara.py` | 8 tests with a tiny generated rule, no network, no sample |

## Rules

The rules are not in the image. `make yara` (`scripts/compile-yara.sh`) compiles `MODULES_DIR/yara` **with this image**, so
the compiled file always matches the `yara-python` that loads it, and writes `yara-compiled/rules.yarc`, mounted read-only
at `/compiled`.

- The namespace of a rule file is its path: `yara/<org>/<Family>.yar` gives `<org>_<Family>`.
- A file that does not compile is skipped. A skipped file under `yara/<LAB_ORG>/` refuses the whole compile; a skipped
  third-party file is only listed.
- `config/excluded-rules.txt` lists rule files to leave out (known noise), one path per line relative to `MODULES_DIR/yara`.
- The previous file is kept as `rules.yarc.previous`; if the service is not healthy with the new one, it is put back.

## Configuration

| Variable (compose `environment`) | Default | Meaning |
|---|---|---|
| `MAX_SAMPLE_MB` | `100` | a larger sample is skipped; `compose.yaml` sets it from `MAX_SAMPLE_MB` in `.env` (1000) |
| `KARTON_YARA_RULES` | `/compiled/rules.yarc` | the compiled rules |
| `KARTON_YARA_TIMEOUT_SECONDS` | `60` | per-file watchdog; on timeout the scan is killed and the sample gets no attribute |

The service never calls the Malpedia download of the tool, and the image holds no `config.ini`. A `config.ini` with a
token must never be copied into this folder or the image.

## Tests

Run the tests with `make test`, from `cti-infra/mwdb`.

## Troubleshooting

| Symptom | Cause and remedy |
|---|---|
| `karton-yara` restarts, "rules file not found" | no `yara-compiled/rules.yarc`: `make yara` |
| A new rule never matches | its file was skipped as broken (`make yara-check` prints every skip), or it is in `config/excluded-rules.txt` |
| `make yara` says REFUSED | a lab rule file does not compile; the running rules were not touched |
