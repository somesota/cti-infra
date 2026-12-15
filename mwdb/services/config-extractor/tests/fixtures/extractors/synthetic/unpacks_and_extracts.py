"""SYNTHETIC test module (harmless): returns a configuration and a child in one MACO model."""
from maco.extractor import Extractor
from maco.model import ExtractorModel

CHILD = b"synthetic child of the module that does both\n" * 4


class UnpacksAndExtracts(Extractor):
    """synthetic module: a configuration and a child"""

    family = "SyntheticBoth"
    author = "lab-test"
    last_modified = "2026-12-15"
    yara_rule = """
rule synthetic_unpacks_and_extracts
{
    strings:
        $marker = "SYNTH-BOTH"
    condition:
        $marker
}
"""

    def run(self, stream, matches):
        return ExtractorModel(
            family=self.family,
            http=[ExtractorModel.Http(uri="http://c2.example.test/both.php", usage="c2")],
            other={"parent_tags": ["packer:synthetic"], "child_tags": ["unpacker:synthetic"]},
            binaries=[ExtractorModel.Binary(datatype="payload", data=CHILD, other={"name": "child.bin"})],
        )
