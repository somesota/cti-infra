"""Compile a rules folder into one file and check the result. Runs INSIDE the karton-yara image.

Called by scripts/compile-yara.sh, never by hand:
    python /scripts/compile_yara.py RULES_DIR OUTPUT_FILE EXCLUDE_FILE STRICT_FOLDER

Uses the image's own compiler (yara_classifier.YaraManager.compiler), so the file always matches the yara-python that will
load it. A rule file that does not compile is skipped by the compiler; here every skip is printed, and a skip inside
STRICT_FOLDER (the lab's own rules) is an error. Then the output is loaded back and its rules counted.
Exit codes: 0 ok, 1 a lab rule file is broken or the output cannot be loaded.
"""
import logging
import sys
from pathlib import Path

import yara
from yara_classifier import YaraManager


class SkipCollector(logging.Handler):
    """Keep the compiler's "Skipping broken file" warnings."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message.startswith("Skipping broken file"):
            self.messages.append(message)


def main() -> int:
    rules_dir, output_file, exclude_file, strict_folder = sys.argv[1:5]
    collector = SkipCollector()
    logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(levelname)s %(message)s")
    logging.getLogger().addHandler(collector)

    lab_root = Path(rules_dir) / strict_folder
    lab_files = sorted(path for path in lab_root.rglob("*") if path.suffix in (".yar", ".yara", ".txt"))
    lab_names = {path.name for path in lab_files}
    YaraManager().compiler(rules_dir, output_file, exclude_file)

    broken_lab = [message for message in collector.messages
                  if message.split("Skipping broken file ", 1)[1].split(":", 1)[0] in lab_names]
    rule_count = sum(1 for _ in yara.load(output_file))        # proves the file loads with this yara-python
    print(f"compiled: {rule_count} public rules, {len(collector.messages)} rule files skipped as broken")
    print(f"lab rule files ({len(lab_files)} in {strict_folder}/, {len(broken_lab)} broken): "
          + ", ".join(path.stem for path in lab_files))
    for message in broken_lab:
        print(f"ERROR lab rule file does not compile: {message}", file=sys.stderr)
    return 1 if broken_lab else 0


if __name__ == "__main__":
    sys.exit(main())
