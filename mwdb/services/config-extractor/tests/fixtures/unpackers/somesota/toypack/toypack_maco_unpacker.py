#!/usr/bin/env python3
"""MACO wrapper for the unpacker (TEMPLATE). Static only (Rule 0).

Thin adapter: the lab's ``karton-unpacker`` service loads the MACO class below through configextractor-py, and
``devops-utils/maco/.venv/bin/maco <folder> <file> --binarydir out/`` runs it. All the logic and the standalone command line
live in the sibling module ``unpacker_core.py`` (``python3 -I unpacker_core.py --input packed.bin --output-dir out/``);
this file only runs the core's ``unpack()`` and maps its ``UnpackResult`` to the MACO model. Nothing is ever run (Rule 0).

Two files, one parser id ``somesota.<folder>.unpacker.<Class>``:
- ``unpacker_core.py``: the unpacker you read and run (``unpack()`` plus its command line), no maco;
- ``unpacker.py`` (this file): the MACO class and the model mapping, importing the core as a sibling.

To make a new unpacker, change the class attributes below (``family``, ``yara_rule``) and the PER-UNPACKER block in
``unpacker_core.py``. Rules: README.md in this folder.
"""

import tempfile
from pathlib import Path
from typing import Any, BinaryIO

try:  # the MACO library view (karton-unpacker, devops-utils/maco); only this wrapper needs it (guarded import)
    from maco.exceptions import AnalysisAbortedException
    from maco.extractor import Extractor
    from maco.model import ExtractorModel
except ImportError:  # imported for the class base when maco is absent (the core and its CLI need none of it)
    AnalysisAbortedException = None
    Extractor = object
    ExtractorModel = None

from .toypack_unpacker import (  # the core beside this file (relative import, see README)
    CHILD_RELATION,
    UNPACKER_NAME,
    UNPACKER_VERSION,
    ExtractionFailed,
    Limits,
    unpack,
    STATUS_FAILED,
    STATUS_NOT_APPLICABLE,
)


class ToyPackUnpacker(Extractor):  # MACO class: one per file, base written exactly "(Extractor)", colon right after
    """TOYPACK1 toy unpacker (template). The docstring is the description the library shows."""

    family = "ToyPack"  # internal family name (PascalCase), required by MACO
    author = "somesota"
    last_modified = "2026-11-26"  # required by MACO (YYYY-MM-DD)
    sharing = "TLP:CLEAR"
    # Mandatory in the lab: without it MACO runs the class on every file. yara-x syntax, never a "global" rule.
    yara_rule = """
rule toypack_unpacker_gate
{
    strings:
        $magic = "TOYPACK1"
    condition:
        $magic at 0
}
"""

    def run(self, stream: BinaryIO, matches: list) -> Any:
        return run_as_maco(self, stream)


def run_as_maco(extractor: Any, stream: BinaryIO) -> Any:
    """Run the core's ``unpack()`` on the stream and map its ``UnpackResult`` to an ``ExtractorModel``.

    ``not_applicable`` raises ``AnalysisAbortedException`` (the library then reports nothing); ``failed`` raises
    ``ExtractionFailed`` (the library records an exception); ``unpacked``, ``identified`` and ``refused`` give a model whose
    ``other`` holds the unpacker's verdict and tags and whose ``binaries`` hold the children (``datatype=payload``). The
    children are read back into memory before the private folder is removed. Nothing is ever run (Rule 0).
    """
    if ExtractorModel is None:
        raise RuntimeError("maco is not installed: the MACO entry needs it (the command line does not)")
    limits = Limits.from_env()
    data = stream.read(limits.max_input_bytes + 1)  # one byte over the cap is enough for the core to refuse
    with tempfile.TemporaryDirectory(prefix=f"maco-{UNPACKER_NAME}-") as directory:
        input_path = Path(directory) / "input.bin"
        input_path.write_bytes(data)
        result = unpack(input_path, Path(directory) / "out", limits)
        if result.status == STATUS_NOT_APPLICABLE:
            raise AnalysisAbortedException(result.message or "not applicable")
        if result.status == STATUS_FAILED:
            raise ExtractionFailed(result.message)
        binaries = [
            ExtractorModel.Binary(
                datatype="payload", data=Path(child.path).read_bytes(), other={"name": child.name, "relation": CHILD_RELATION}
            )
            for child in result.files
        ]
    other = {
        "unpacker": UNPACKER_NAME, "unpacker_version": UNPACKER_VERSION, "status": result.status, "message": result.message,
        "parent_tags": result.parent_tags, "child_tags": result.child_tags, "notes": result.notes,
    }
    return ExtractorModel(family=extractor.family, other=other, binaries=binaries)
