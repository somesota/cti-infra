# Tests of karton_fingerprint.py on generated files. Run inside the image: make test

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, "/app")

import karton_fingerprint as wrapper  # noqa: E402


class WrapperTest(unittest.TestCase):
    def test_build_attributes_shapes_values(self):
        results = {"imphash": "ab", "pe_sections": [{"index": 0}, {"index": 1}], "tlsh": None, "x": ""}
        self.assertEqual(
            wrapper.build_attributes(results),
            {"imphash": ["ab"], "pe_sections": [{"index": 0}, {"index": 1}]},
        )

    def test_non_pe_file_gets_only_tlsh_or_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data.bin"
            path.write_bytes(bytes(range(256)) * 64)
            attributes = wrapper.fingerprint_file(path)
        self.assertLessEqual(set(attributes), {"tlsh"})

    def test_small_text_file_does_not_raise(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "t.txt"
            path.write_bytes(b"hello")
            self.assertIsInstance(wrapper.fingerprint_file(path), dict)

    def test_filters_match_classifier_pe_output(self):
        headers = {"type": "sample", "stage": "recognized", "kind": "runnable", "platform": "win64", "extension": "dll"}
        task = wrapper.Task(headers)
        self.assertTrue(task.matches_filters(wrapper.FingerprintKarton.filters))
        self.assertFalse(
            wrapper.Task({**headers, "kind": "archive"}).matches_filters(wrapper.FingerprintKarton.filters)
        )

    def test_result_task_headers_for_reporter(self):
        task = wrapper.Task(
            {"type": "sample", "stage": "recognized", "kind": "runnable", "platform": "win32", "extension": "exe"}
        )
        result = wrapper.FingerprintKarton.build_result_task(task, b"x", {"tlsh": ["T1"]})
        self.assertEqual(result.headers["stage"], "analyzed")
        self.assertEqual(result.headers["extension"], "exe")
        self.assertEqual(result.payload["attributes"], {"tlsh": ["T1"]})


if __name__ == "__main__":
    unittest.main()
