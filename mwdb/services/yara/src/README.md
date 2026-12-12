# yara-classifier

Command-line tool and Python module for YARA rules: download from Malpedia, compilation of a rules folder into one
file, scan of files. The tool has no dependency on Karton; `karton-yara` in the parent folder wraps it.

## Usage

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/). The commands run from this folder.

| Command | Action |
|---|---|
| `uv run yara-classifier compiler --rules-dir DIR --output-path FILE [--exclude-file FILE]` | Compiles every `.yar`, `.yara` and `.txt` file under `DIR` into `FILE`. |
| `uv run yara-classifier scanner --yara FILE --target PATH [--limit N] [--save FILE]` | Scans one file, or every file under a folder, with the compiled rules. `--save` writes the matches as JSON. |
| `uv run yara-classifier malpedia --download-dir DIR [--families win,elf] [--exclude-auto]` | Downloads the rule files of the Malpedia families whose identifier starts with one of the categories. |

The tool writes its log to `yara_classifier.log` in the current folder.

```python
from yara_classifier import YaraManager

manager = YaraManager()
manager.compiler("rules/", "rules.yarc")
matches = manager.scanner("rules.yarc", "/path/to/file")  # yara match objects: .namespace, .rule
```

## Behaviour

- **Namespace.** The namespace of a rule file is its path relative to the rules folder, without suffix, `/` replaced
  by `_`: `lab/Family.yar` gives `lab_Family`.
- **Broken rule file.** A file that does not compile is logged (`Skipping broken file`) and left out; the compilation
  continues.
- **Exclusion list.** One path per line, relative to the rules folder; `#` starts a comment. Default:
  `excluded-rules.txt` next to the output file.
- **Compiled file.** A compiled file is loaded only by the `yara-python` version that compiled it.
- **Malpedia.** The API address and the token are read from `config.ini` next to `yara_classifier.py`, section
  `[malpedia]`, keys `malpedia_api` and `malpedia_token`. The file holds a secret and is not committed. A rate-limit
  answer is retried after one hour.

## Files

| File | Content |
|---|---|
| `yara_classifier.py` | the module; `VERSION` is the version of the tool |
| `pyproject.toml` | dependencies at exact versions, the `yara-classifier` command, the build settings |
