"""SYNTHETIC test module (harmless): a second valid config for the same input; its ``family`` is not PascalCase, so the class name is used."""
from maco.extractor import Extractor
from maco.model import ExtractorModel


class SecondValid(Extractor):
    """synthetic extractor: second result, family name fallback"""

    family = "second_valid"
    author = "lab-test"
    last_modified = "2026-12-09"
    yara_rule = """
rule synthetic_second_valid
{
    strings:
        $marker = "SYNTH-OK"
    condition:
        $marker
}
"""

    def run(self, stream, matches):
        print("synthetic parser banner")  # a module may print: it must never reach the --json output
        return ExtractorModel(family=self.family, version="second")
