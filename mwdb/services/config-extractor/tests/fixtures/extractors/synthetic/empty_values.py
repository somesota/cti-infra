"""SYNTHETIC test module (harmless): returns a model with nothing but the family (no config, silently)."""
from maco.extractor import Extractor
from maco.model import ExtractorModel


class EmptyValues(Extractor):
    """synthetic extractor: family only"""

    family = "SyntheticEmpty"
    author = "lab-test"
    last_modified = "2026-12-09"
    yara_rule = """
rule synthetic_empty_values
{
    strings:
        $marker = "SYNTH-EMPTY"
    condition:
        $marker
}
"""

    def run(self, stream, matches):
        return ExtractorModel(family=self.family)
