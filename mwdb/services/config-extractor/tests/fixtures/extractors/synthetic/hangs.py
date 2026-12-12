"""SYNTHETIC test module (harmless): loops forever (must be killed at the parser timeout)."""
from maco.extractor import Extractor
from maco.model import ExtractorModel


class Hangs(Extractor):
    """synthetic extractor: hangs"""

    family = "SyntheticHangs"
    author = "lab-test"
    last_modified = "2026-12-09"
    yara_rule = """
rule synthetic_hangs
{
    strings:
        $marker = "SYNTH-HANG"
    condition:
        $marker
}
"""

    def run(self, stream, matches):
        while True:
            pass
