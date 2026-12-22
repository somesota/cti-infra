# fingerprint

Command-line tool and Python module that computes the fingerprints of a file. Static parsing only: the file is never
executed. The tool has no dependency on Karton; `karton-fingerprint` in the parent folder wraps it.

| Fingerprint | Input | Source |
|---|---|---|
| `tlsh` | any file large enough for TLSH | `py-tlsh` |
| `imphash` | PE | `pefile` |
| `authentihash` | PE | `lief` (SHA-256) |
| `richhash`, `richpvhash` | PE with a Rich header | MD5 of the decoded Rich data, with and without the product counts |
| `pe_sections` | PE | per section: index, name, addresses, sizes, characteristics, entropy, MD5; 256 sections at most |

A fingerprint that cannot be computed is omitted. A malformed PE does not raise.

## Usage

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/). `py-tlsh` has no Linux wheel: its installation needs a C++
compiler and cmake.

```bash
uv run fingerprint <file>          # from this folder; prints the fingerprints as JSON
```

```python
import fingerprint

results = fingerprint.run("/path/to/file")  # {"tlsh": "T1...", "imphash": "...", ...}
```

## Files

| File | Content |
|---|---|
| `fingerprint.py` | the module; `VERSION` is the version of the tool |
| `pyproject.toml` | dependencies at exact versions, the `fingerprint` command, the build settings |
