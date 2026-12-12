# Karton service karton.fingerprint: runs fingerprint.py on classified executables and sends the results as
# attributes. Documentation: README.md

import os
import tempfile
from pathlib import Path
from typing import Any

from karton.core import Karton, Task

import fingerprint

# Larger samples are skipped. Same value as the upload limit of the stack; the tmpfs of the container is sized for it.
MAX_SAMPLE_BYTES = int(os.environ.get("MAX_SAMPLE_MB", "100")) * 1_000_000
TEMP_DIRECTORY = "/tmp"


def build_attributes(results: dict[str, Any]) -> dict[str, list[Any]]:
    """Turn fingerprint results into the reporter's ``{key: [values]}`` shape."""
    attributes: dict[str, list[Any]] = {}
    for key, value in results.items():
        if value in (None, "", []):
            continue
        attributes[key] = value if isinstance(value, list) else [value]
    return attributes


def fingerprint_file(path: Path) -> dict[str, list[Any]]:
    """Run the tool on one file and return reporter attributes (empty dict if nothing computed)."""
    return build_attributes(fingerprint.run(path))


class FingerprintKarton(Karton):
    """Adds fingerprint attributes to executables and dumps."""

    identity = "karton.fingerprint"
    filters = [
        {"type": "sample", "stage": "recognized", "kind": "runnable"},
        {"type": "sample", "stage": "recognized", "kind": "dump"},
    ]

    def process(self, task: Task) -> None:
        """Download the sample, fingerprint it, and send the attributes to the reporter."""
        sample = task.get_resource("sample")
        if (sample.size or 0) > MAX_SAMPLE_BYTES:
            self.log.warning("Skipping %s: %d bytes, limit %d", sample.sha256, sample.size, MAX_SAMPLE_BYTES)
            return

        attributes = self.compute_attributes(sample)
        if not attributes:
            self.log.info("No fingerprint computed for %s", sample.sha256)
            return

        self.log.info("Fingerprinted %s: %s", sample.sha256, ", ".join(sorted(attributes)))
        for key, values in attributes.items():
            if key != "pe_sections":
                self.log.info("  %s = %s", key, values[0])
        if "pe_sections" in attributes:
            self.log.info("  pe_sections = %d section(s)", len(attributes["pe_sections"]))
        self.send_task(self.build_result_task(task, sample, attributes))

    def compute_attributes(self, sample: Any) -> dict[str, list[Any]] | None:
        """Download to a private temp file and fingerprint it; log and return None on any failure."""
        try:
            with tempfile.TemporaryDirectory(dir=TEMP_DIRECTORY) as directory:
                path = Path(directory) / "sample.bin"
                sample.download_to_file(str(path))
                return fingerprint_file(path)
        except Exception:
            # A malformed sample must not crash the worker: log the traceback, drop this task.
            self.log.exception("Fingerprint failed for %s", sample.sha256)
            return None

    @staticmethod
    def build_result_task(task: Task, sample: Any, attributes: dict[str, list[Any]]) -> Task:
        """Build the ``analyzed`` task that karton-mwdb-reporter turns into MWDB attributes."""
        headers = {"type": "sample", "stage": "analyzed", "kind": task.headers["kind"]}
        for optional_key in ("platform", "extension"):
            if task.headers.get(optional_key) is not None:
                headers[optional_key] = task.headers[optional_key]
        return Task(headers, payload={"sample": sample, "attributes": attributes})


if __name__ == "__main__":
    service = FingerprintKarton()
    service.log.info("fingerprint tool version %s", fingerprint.VERSION)
    service.loop()
