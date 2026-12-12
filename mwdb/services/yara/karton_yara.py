# Karton service karton.yara: scans classified samples with yara_classifier.py and sends the matches as the
# yara_matches attribute. Documentation: README.md

import logging
import multiprocessing
import os
import tempfile
from pathlib import Path
from typing import Any

from karton.core import Karton, Task

import yara_classifier

# Larger samples are skipped. Same value as the upload limit of the stack; the tmpfs of the container is sized for it.
MAX_SAMPLE_BYTES = int(os.environ.get("MAX_SAMPLE_MB", "100")) * 1_000_000
TEMP_DIRECTORY = "/tmp"
MAX_MATCHES = 50  # a generic rule set can hit dozens of weak rules on one file; cap what is written to MWDB
ATTRIBUTE_NAME = "yara_matches"
DEFAULT_RULES_PATH = "/compiled/rules.yarc"
DEFAULT_TIMEOUT_SECONDS = 60
SCANNED_KINDS = ("runnable", "dump", "document", "script")


def check_rules_file(rules_path: Path) -> None:
    """Exit at startup if the rules are missing or cannot be loaded by the tool (e.g. compiled by another yara-python).

    The load check is the tool's own: ``scanner`` runs on an empty file, and the child reports a failing ``yara.load``.
    """
    if not rules_path.is_file():
        raise SystemExit(f"rules file not found: {rules_path}. Compile it with make yara.")
    with tempfile.TemporaryDirectory(dir=TEMP_DIRECTORY) as directory:
        probe_path = Path(directory) / "probe.bin"
        probe_path.write_bytes(b"")
        if run_tool_with_watchdog(rules_path, probe_path, DEFAULT_TIMEOUT_SECONDS) is None:
            raise SystemExit(f"the tool cannot load {rules_path}: recompile it with make yara.")


def scan_in_child(rules_path: str, sample_path: str, connection: Any) -> None:
    """Child process: call the tool and send back plain (namespace, rule) pairs, or the error text."""
    try:
        matches = yara_classifier.YaraManager().scanner(rules_path, sample_path)
        connection.send(("ok", [(match.namespace, match.rule) for match in matches]))
    except Exception as error:  # the tool does not catch a failing yara.load: report it, do not crash silently
        connection.send(("error", repr(error)))


def run_tool_with_watchdog(rules_path: Path, sample_path: Path, timeout_seconds: int) -> list[tuple] | None:
    """Run ``YaraManager.scanner`` in a child process that is killed after ``timeout_seconds``.

    The tool has no timeout and a signal handler cannot interrupt the C scan, hence a process. Returns the matches as
    (namespace, rule) pairs, or None on timeout or error (logged).
    """
    log = logging.getLogger("karton.yara")
    receiver, sender = multiprocessing.Pipe(duplex=False)
    child = multiprocessing.get_context("fork").Process(
        target=scan_in_child, args=(str(rules_path), str(sample_path), sender)
    )
    child.start()
    sender.close()
    if not receiver.poll(timeout_seconds):
        child.kill()
        child.join()
        log.warning("YARA scan killed after %d s (the tool has no timeout, partial matches are lost)", timeout_seconds)
        return None
    status, result = receiver.recv() if receiver.poll() else ("error", "child exited without result")
    child.join()
    if status != "ok":
        log.error("tool scanner failed: %s", result)
        return None
    return result


def build_values(matches: list[tuple]) -> list[str]:
    """Map the tool's (namespace, rule) matches to sorted unique ``namespace:rule`` strings, capped at MAX_MATCHES."""
    return sorted({f"{namespace}:{rule}" for namespace, rule in matches})[:MAX_MATCHES]


def build_attributes(values: list[str]) -> dict[str, list[str]]:
    """Reporter shape ``{key: [values]}``; empty when nothing matched (no attribute is better than an empty one)."""
    return {ATTRIBUTE_NAME: values} if values else {}


class YaraKarton(Karton):
    """Adds the ``yara_matches`` attribute to classified samples."""

    identity = "karton.yara"
    filters = [{"type": "sample", "stage": "recognized", "kind": kind} for kind in SCANNED_KINDS]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.timeout_seconds = int(os.environ.get("KARTON_YARA_TIMEOUT_SECONDS", DEFAULT_TIMEOUT_SECONDS))
        self.rules_path = Path(os.environ.get("KARTON_YARA_RULES", DEFAULT_RULES_PATH))
        check_rules_file(self.rules_path)
        self.log.info(
            "rules %s, timeout %d s, kinds %s", self.rules_path, self.timeout_seconds, ",".join(SCANNED_KINDS)
        )

    def process(self, task: Task) -> None:
        """Download the sample, let the tool scan it, and send the matches to the reporter."""
        sample = task.get_resource("sample")
        if (sample.size or 0) > MAX_SAMPLE_BYTES:
            self.log.warning("Skipping %s: %d bytes, limit %d", sample.sha256, sample.size, MAX_SAMPLE_BYTES)
            return
        values = self.scan_sample(sample)
        if not values:
            self.log.info("No YARA match for %s", sample.sha256)
            return
        self.log.info("YARA matches for %s: %d (%s)", sample.sha256, len(values), ", ".join(values[:5]))
        self.send_task(self.build_result_task(task, sample, build_attributes(values)))

    def scan_sample(self, sample: Any) -> list[str] | None:
        """Download to a private temp file and call the tool; log and return None on any failure."""
        try:
            with tempfile.TemporaryDirectory(dir=TEMP_DIRECTORY) as directory:
                path = Path(directory) / "sample.bin"
                sample.download_to_file(str(path))
                matches = run_tool_with_watchdog(self.rules_path, path, self.timeout_seconds)
                return None if matches is None else build_values(matches)
        except Exception:
            # A download or process error must not crash the worker: log it, drop this task.
            self.log.exception("YARA scan failed for %s", sample.sha256)
            return None

    @staticmethod
    def build_result_task(task: Task, sample: Any, attributes: dict[str, list[str]]) -> Task:
        """Build the ``analyzed`` task that karton-mwdb-reporter turns into MWDB attributes (no tags, no comments)."""
        headers = {"type": "sample", "stage": "analyzed", "kind": task.headers["kind"]}
        for optional_key in ("platform", "extension"):
            if task.headers.get(optional_key) is not None:
                headers[optional_key] = task.headers[optional_key]
        return Task(headers, payload={"sample": sample, "attributes": attributes})


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    YaraKarton().loop()
