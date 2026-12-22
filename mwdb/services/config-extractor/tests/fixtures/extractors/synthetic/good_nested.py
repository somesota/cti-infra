"""SYNTHETIC test module (harmless): returns a MACO model with bytes and nested values in ``other``."""
from maco.extractor import Extractor
from maco.model import ExtractorModel


class GoodNested(Extractor):
    """synthetic extractor: bytes and nested values"""

    family = "SyntheticGood"
    author = "lab-test"
    last_modified = "2026-12-09"
    yara_rule = """
rule synthetic_good_nested
{
    strings:
        $marker = "SYNTH-OK"
    condition:
        $marker
}
"""

    def run(self, stream, matches):
        return ExtractorModel(
            family=self.family,
            version="1.2.3",
            http=[ExtractorModel.Http(uri="http://c2.example.test/gate.php", usage="c2")],
            other={"cryptokey": b"\x00\x01\xfe\xff", "nested": {"blob": b"ab", "pair": [1, 2]}},
        )
