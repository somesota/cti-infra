# Tests of karton_yara.py with the real tool and a generated rule. Run inside the image: make test

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, "/app")

import yara  # noqa: E402

import karton_yara as wrapper  # noqa: E402
import yara_classifier  # noqa: E402

TEST_RULE = 'rule TestMarker { strings: $a = "HARMLESS-TEST-MARKER-123" condition: $a }\n'


def make_test_yarc(directory: Path) -> Path:
    """Test setup only: produce a .yarc input with plain yara-python (in production the user compiles with the tool)."""
    rules_path = directory / "rules.yarc"
    yara.compile(source=TEST_RULE, includes=False).save(str(rules_path))
    return rules_path


class WrapperTest(unittest.TestCase):
    def test_compiler_skips_broken_and_excluded_files(self):
        with tempfile.TemporaryDirectory() as directory:
            rules = Path(directory) / "rules"
            (rules / "lab").mkdir(parents=True)
            (rules / "lab" / "Good.yar").write_text(TEST_RULE)
            (rules / "lab" / "Broken.yar").write_text("rule Broken { condition: ")
            (rules / "lab" / "Noise.yar").write_text(TEST_RULE.replace("TestMarker", "Noise"))
            exclude = Path(directory) / "excluded.txt"
            exclude.write_text("lab/Noise.yar  # known noise\n")
            output = Path(directory) / "rules.yarc"
            yara_classifier.YaraManager().compiler(str(rules), str(output), str(exclude))
            compiled = [rule.identifier for rule in yara.load(str(output))]
            hit = Path(directory) / "hit.bin"
            hit.write_bytes(b"HARMLESS-TEST-MARKER-123")
            matches = yara_classifier.YaraManager().scanner(str(output), str(hit))
        self.assertEqual(compiled, ["TestMarker"])
        self.assertEqual([(match.namespace, match.rule) for match in matches], [("lab_Good", "TestMarker")])

    def test_scan_through_tool_and_watchdog(self):
        with tempfile.TemporaryDirectory() as directory:
            rules_path = make_test_yarc(Path(directory))
            hit = Path(directory) / "hit.bin"
            hit.write_bytes(b"xx HARMLESS-TEST-MARKER-123 yy")
            miss = Path(directory) / "miss.bin"
            miss.write_bytes(b"nothing here")
            hits = wrapper.run_tool_with_watchdog(rules_path, hit, 20)
            misses = wrapper.run_tool_with_watchdog(rules_path, miss, 20)
        self.assertEqual(wrapper.build_values(hits), ["default:TestMarker"])
        self.assertEqual(misses, [])

    def test_watchdog_kills_slow_scan_and_reports_load_error(self):
        with tempfile.TemporaryDirectory() as directory:
            rules_path = make_test_yarc(Path(directory))
            sample = Path(directory) / "x.bin"
            sample.write_bytes(b"x")
            self.assertIsNone(wrapper.run_tool_with_watchdog(rules_path, sample, 0))
            broken = Path(directory) / "broken.yarc"
            broken.write_bytes(b"not a yarc")
            self.assertIsNone(wrapper.run_tool_with_watchdog(broken, sample, 20))

    def test_startup_check_accepts_good_file_refuses_missing_and_unloadable(self):
        with tempfile.TemporaryDirectory() as directory:
            rules_path = make_test_yarc(Path(directory))
            wrapper.check_rules_file(rules_path)
            broken = Path(directory) / "broken.yarc"
            broken.write_bytes(b"not a yarc")
            for bad_path in (broken, Path(directory) / "absent.yarc"):
                with self.assertRaises(SystemExit):
                    wrapper.check_rules_file(bad_path)

    def test_values_are_capped_sorted_unique(self):
        matches = [("n", f"r{index:03d}") for index in range(80)] * 2
        values = wrapper.build_values(matches)
        self.assertEqual(len(values), wrapper.MAX_MATCHES)
        self.assertEqual(values, sorted(values))

    def test_attributes_empty_without_match(self):
        self.assertEqual(wrapper.build_attributes([]), {})
        self.assertEqual(wrapper.build_attributes(["a:b"]), {"yara_matches": ["a:b"]})

    def test_filters_match_classifier_kinds(self):
        headers = {"type": "sample", "stage": "recognized", "kind": "runnable", "platform": "win64", "extension": "dll"}
        for kind in ("runnable", "dump", "document", "script"):
            self.assertTrue(wrapper.Task({**headers, "kind": kind}).matches_filters(wrapper.YaraKarton.filters))
        for kind in ("archive", "raw", "ascii"):
            self.assertFalse(wrapper.Task({**headers, "kind": kind}).matches_filters(wrapper.YaraKarton.filters))

    def test_result_task_has_attributes_only(self):
        task = wrapper.Task(
            {"type": "sample", "stage": "recognized", "kind": "script", "platform": "win32", "extension": "ps1"}
        )
        result = wrapper.YaraKarton.build_result_task(task, b"x", {"yara_matches": ["a:b"]})
        self.assertEqual(result.headers["stage"], "analyzed")
        self.assertEqual(result.headers["extension"], "ps1")
        self.assertEqual(set(result.payload), {"sample", "attributes"})


if __name__ == "__main__":
    unittest.main()
