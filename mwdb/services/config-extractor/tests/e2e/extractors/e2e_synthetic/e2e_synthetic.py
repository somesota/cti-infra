"""TEST-ONLY MACO extractor for the live end-to-end check of karton-config-extractor (harmless, never part of the lab modules).

Fires only on a file that contains the marker below. The values are documentation-range placeholders, not indicators.
Mounted by ``compose.e2e.override.yaml`` for the duration of the test, then removed (README, section 5).
"""
from maco.extractor import Extractor
from maco.model import ExtractorModel


class E2eSynthetic(Extractor):
    """test-only extractor for the config extractor end-to-end check"""

    family = "E2eSynthetic"
    author = "lab-e2e-test"
    last_modified = "2026-12-09"
    yara_rule = """
rule e2e_synthetic
{
    strings:
        $marker = "LAB-E2E-CONFIG-TEST"
    condition:
        $marker
}
"""

    def run(self, stream, matches):
        return ExtractorModel(
            family=self.family,
            version="e2e-1",
            http=[ExtractorModel.Http(uri="http://c2.example.test/e2e.php", usage="c2")],
            other={"cryptokey": b"\x00\x01\xfe\xff", "note": "synthetic end-to-end config"},
        )
