"""SYNTHETIC test module (harmless): raises when it runs (the others must still deliver)."""
from maco.extractor import Extractor
from maco.model import ExtractorModel


class RaisesError(Extractor):
    """synthetic extractor: raises"""

    family = "SyntheticRaises"
    author = "lab-test"
    last_modified = "2026-12-09"
    yara_rule = """
rule synthetic_raises_error
{
    strings:
        $marker = "SYNTH-OK"
    condition:
        $marker
}
"""

    def run(self, stream, matches):
        raise RuntimeError("synthetic parser failure")
