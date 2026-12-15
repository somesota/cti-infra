# Karton service around configextractor-py: runs MACO modules on classified executables. A module may extract a
# configuration, unpack children, or both: each result is handled by what it contains. Documentation: README.md

import hashlib
import logging
import os
import re
import shutil
import signal
from pathlib import Path
from typing import Any

from karton.core import Karton, Resource, Task

DEFAULT_REQUIREMENTS = Path(__file__).with_name("module-requirements.txt")
READY_FILE = Path("/tmp/ready")  # the container healthcheck: the modules are loaded
MAX_FAMILY_CHARACTERS = 32  # MWDB stores the config family in a String(32) column
VERDICT_KEYS = ("unpacker", "parent_tags", "child_tags")  # in ``other``: it is an unpacker's verdict, not a config


def copy_modules(sources: list[Path], work: Path) -> list[str]:
    """Fresh writable copy of the module roots: the library writes next to the modules (environments, temporary files).

    A folder of modules without a requirement file gets the image's default list: every module has an environment.
    """
    shutil.rmtree(work, ignore_errors=True)
    for source in sources:
        copy = work / source.name
        shutil.copytree(source, copy, ignore=shutil.ignore_patterns(".venv", "__pycache__"))
        for folder in {path.parent for path in copy.rglob("*.py")}:
            if not (folder / "requirements.txt").exists() and not (folder / "pyproject.toml").exists():
                shutil.copyfile(DEFAULT_REQUIREMENTS, folder / "requirements.txt")
    return [str(work / source.name) for source in sources]


def load_library(sources: list[Path], work: Path) -> Any | None:
    """The library with every module registered, or None when the folders hold no module."""
    if not any(True for source in sources for _ in source.rglob("*.py")):
        return None
    from configextractor.frameworks import MACO
    from configextractor.main import ConfigExtractor

    return ConfigExtractor(
        copy_modules(sources, work),
        logger=logging.getLogger("configextractor"),
        create_venv=True,
        framework_classes=[MACO],
    )


def jsonable(value: Any) -> Any:
    """A model dump as JSON types: bytes become ``{"__bytes_hex__": "<hex>"}``."""
    if isinstance(value, (bytes, bytearray)):
        return {"__bytes_hex__": bytes(value).hex()}
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(item) for item in value]
    return value


def family_header(prefix: str, family: Any) -> str:
    """The ``family`` header of a config task: prefix + class family, ``[A-Za-z0-9._:-]`` only, 32 characters."""
    name = family[0] if isinstance(family, list) and family else family
    return re.sub(r"[^A-Za-z0-9._:-]", "_", f"{prefix}{name or 'unknown'}")[:MAX_FAMILY_CHARACTERS]


def has_config(model: dict) -> bool:
    """True when the model holds more than its family: any field, except an ``other`` that is an unpacker's verdict."""
    verdict = any(key in (model.get("other") or {}) for key in VERDICT_KEYS)
    return any(value for key, value in model.items() if key != "family" and not (key == "other" and verdict))


def kill_leftovers(work: Path) -> None:
    """Kill module processes that outlived the run: at its timeout the library stops its worker, not the module."""
    for entry in Path("/proc").iterdir():
        try:
            if entry.name.isdigit() and (entry / "cmdline").read_bytes().startswith(str(work).encode()):
                os.kill(int(entry.name), signal.SIGKILL)
        except OSError:
            pass


class ConfigExtractorKarton(Karton):
    identity = os.environ.get("KARTON_IDENTITY") or "karton.config-extractor"
    filters = [
        {"type": "sample", "stage": "recognized", "kind": "runnable", "platform": platform}
        for platform in ("win32", "win64")
    ]
    persistent = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.prefix = os.environ.get("CONFIG_EXTRACTOR_FAMILY_PREFIX", "config:")
        self.timeout = int(os.environ.get("CONFIG_EXTRACTOR_PARSER_TIMEOUT_SECONDS", "30"))
        self.max_depth = int(os.environ.get("UNPACKER_MAX_DEPTH", "3"))
        self.max_bytes = int(os.environ.get("MAX_SAMPLE_MB", "100")) * 1_000_000
        self.work = Path(os.environ.get("CONFIG_EXTRACTOR_WORK_DIR", "/work")) / "modules"
        sources = [Path(item) for item in os.environ.get("CONFIG_EXTRACTOR_DIRS", "").split(":") if item]
        self.library = load_library(sources, self.work)
        modules = sorted(self.library.parsers) if self.library else []
        if self.library and not modules:
            raise SystemExit("module files found, but the library registered none (see its log lines above)")
        self.log.info(
            "%s ready, %d module(s): %s",
            self.identity,
            len(modules),
            ", ".join(modules) or "none, tasks are skipped",
        )
        READY_FILE.touch()

    def process(self, task: Task) -> None:
        sample = task.get_resource("sample")
        level, chain = task.get_payload("extraction_level", 0), task.get_payload("unpack_chain", [])
        if not self.library:
            return
        if (sample.size or 0) > self.max_bytes:
            self.log.warning("%s skipped: %d bytes, limit %d", sample.sha256, sample.size, self.max_bytes)
            return
        may_unpack = level < self.max_depth and sample.sha256 not in chain
        with sample.download_temporary_file() as handle:
            results = self.library.run_parsers(handle.name, timeout=self.timeout).get("MACO", [])
        kill_leftovers(self.work)
        for result in results:
            model = result.get("config") or {}
            binaries = model.pop("binaries", [])
            other = model.get("other") or {}
            if result.get("exception"):
                error = str(result["exception"]).strip()[-300:]
                self.log.warning("%s: %s failed: %s", sample.sha256, result["id"], error)
                continue
            if has_config(model):
                self.send_config(task, sample, result, model)
            if not binaries and not other.get("parent_tags"):
                continue  # the module unpacked nothing
            if may_unpack:
                self.send_children(task, sample, result["id"], other, binaries, level, chain + [sample.sha256])
            else:
                self.log.info(
                    "%s: %s: nothing unpacked is sent: depth %d (limit %d) or already in its own chain",
                    sample.sha256,
                    result["id"],
                    level,
                    self.max_depth,
                )

    def send_config(self, task: Task, sample: Any, result: dict, model: dict) -> None:
        """One config object in MWDB: ``sample`` is the original upload, ``parent`` the file that was read."""
        family = family_header(self.prefix, model.get("family"))
        hits = ", ".join(result.get("yara_hits") or []) or "none"
        payload = {
            "config": jsonable(model),
            "sample": task.get_payload("parent", sample),
            "parent": sample,
            "comments": [f"config-extractor: parser {result['id']}, yara hits: {hits}"],
        }
        self.send_task(Task({"type": "config", "family": family}, payload=payload))
        self.log.info("%s: config of %s sent, family %s", sample.sha256, result["id"], family)

    def send_children(
        self, task: Task, sample: Any, module: str, other: dict, binaries: list, level: int, chain: list[str]
    ) -> None:
        """The module's tags on the sample, and each new binary as a raw sample one level deeper."""
        children, seen = [], set(chain)
        for binary in binaries:
            data = bytes(binary.get("data") or b"")
            digest = hashlib.sha256(data).hexdigest()
            if data and digest not in seen:  # not empty, not the sample or an ancestor, not twice
                seen.add(digest)
                name = os.path.basename(str((binary.get("other") or {}).get("name") or ""))
                children.append((name or digest, data))
        if binaries and not children:
            return  # nothing new came out
        if other.get("parent_tags"):
            payload = {"sample": sample, "tags": other["parent_tags"]}
            self.send_task(Task({"type": "sample", "stage": "analyzed"}, payload=payload))
        for name, data in children:
            payload = {
                "sample": Resource(name, data),
                "parent": sample,
                "extraction_level": level + 1,
                "unpack_chain": chain,
                "tags": other.get("child_tags") or [],
            }
            if task.has_payload("properties"):
                payload["properties"] = task.get_payload("properties")
            self.send_task(Task({"type": "sample", "kind": "raw"}, payload=payload))
        self.log.info(
            "%s: %s gave %d child(ren), tags %s", sample.sha256, module, len(children), other.get("parent_tags") or []
        )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    ConfigExtractorKarton().loop()
