# Tests of the service with synthetic MACO modules and inputs. Run inside the image: make test

import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXTRACTORS = HERE / "fixtures" / "extractors" / "synthetic"
UNPACKERS = HERE / "fixtures" / "unpackers" / "somesota"
sys.path.insert(0, "/app")

from karton.core import Resource, Task  # noqa: E402
from karton.core.test import KartonTestCase  # noqa: E402

import karton_config_extractor as service  # noqa: E402

GOOD_INPUT = b"SYNTH-OK " + b"harmless padding " * 10
CHILD = b"toy child: harmless synthetic bytes for the unpacker template\n" * 4
PACKED = b"TOYPACK1" + zlib.compress(CHILD)
UNPACKER_ID = "somesota.toypack.toypack_maco_unpacker.ToyPackUnpacker"
BOTH_INPUT = b"SYNTH-BOTH " + b"harmless padding " * 10
BOTH_CHILD = b"synthetic child of the module that does both\n" * 4

# One library load per module folder for the whole run: each load builds virtual environments.
_load, _loaded = service.load_library, {}
service.load_library = lambda sources, work: (
    _loaded[tuple(sources)] if tuple(sources) in _loaded else _loaded.setdefault(tuple(sources), _load(sources, work))
)


class ServiceTestCase(KartonTestCase):
    karton_class = service.ConfigExtractorKarton
    modules = EXTRACTORS

    def setUp(self):
        os.environ.update(
            {
                "CONFIG_EXTRACTOR_DIRS": str(self.modules),
                "CONFIG_EXTRACTOR_PARSER_TIMEOUT_SECONDS": "5",
                "CONFIG_EXTRACTOR_WORK_DIR": f"/work/{self.modules.name}",
            }
        )
        super().setUp()

    def run_sample(self, data: bytes, **payload):
        headers = {"type": "sample", "stage": "recognized", "kind": "runnable", "platform": "win32"}
        return self.run_task(Task(headers, payload={"sample": Resource("in.bin", data), **payload}))


class HelpersTest(unittest.TestCase):
    def test_bytes_become_marked_hex(self):
        value = service.jsonable({"k": b"\x00\xff", "t": (1, 2), 4: {"n": None}})
        self.assertEqual(value, {"k": {"__bytes_hex__": "00ff"}, "t": [1, 2], "4": {"n": None}})
        json.dumps(value)

    def test_family_header(self):
        self.assertEqual(service.family_header("config:", "VidarStealer"), "config:VidarStealer")
        self.assertEqual(service.family_header("config:", ["GCleanerLoader"]), "config:GCleanerLoader")
        self.assertEqual(service.family_header("", "Lu mma/X"), "Lu_mma_X")
        self.assertEqual(service.family_header("config:", None), "config:unknown")
        self.assertEqual(len(service.family_header("config:", "A" * 100)), 32)


class ConfigTest(ServiceTestCase):
    def test_every_matching_module_gives_a_config_task_and_a_failing_one_is_isolated(self):
        with self.assertLogs(self.karton.log, level="WARNING") as captured:
            results = self.run_sample(GOOD_INPUT)
        self.assertEqual(
            sorted(task.headers["family"] for task in results), ["config:SyntheticGood", "config:second_valid"]
        )
        self.assertTrue(any("raises_error" in line and "synthetic parser failure" in line for line in captured.output))
        task = next(item for item in results if item.headers["family"] == "config:SyntheticGood")
        self.assertEqual(task.headers["type"], "config")
        self.assertEqual(set(task.payload), {"config", "sample", "parent", "comments"})
        config = task.get_payload("config")
        self.assertEqual(
            config["other"],
            {"cryptokey": {"__bytes_hex__": "0001feff"}, "nested": {"blob": {"__bytes_hex__": "6162"}, "pair": [1, 2]}},
        )
        self.assertEqual(config["http"][0]["uri"], "http://c2.example.test/gate.php")
        self.assertIn(
            "synthetic.good_nested.GoodNested, yara hits: synthetic_good_nested", task.get_payload("comments")[0]
        )
        self.assertEqual(task.get_resource("sample").sha256, task.get_resource("parent").sha256)
        json.dumps(config)

    def test_the_original_sample_is_the_parent_of_an_unpacked_child(self):
        packed = Resource("packed.bin", b"packed " * 20)
        task = self.run_sample(GOOD_INPUT, parent=packed)[0]
        self.assertEqual(task.get_resource("sample").sha256, packed.sha256)
        self.assertEqual(task.get_resource("parent").sha256, hashlib.sha256(GOOD_INPUT).hexdigest())

    def test_nothing_is_sent_without_a_match_or_for_a_model_with_only_its_family(self):
        self.assertEqual(self.run_sample(b"no marker at all " * 10), [])
        self.assertEqual(self.run_sample(b"SYNTH-EMPTY " * 10), [])

    def test_a_hanging_module_is_killed_and_the_others_still_deliver(self):
        started = time.monotonic()
        results = self.run_sample(GOOD_INPUT + b" SYNTH-HANG")
        self.assertLess(time.monotonic() - started, 30)
        self.assertEqual(len(results), 2)
        work = str(self.karton.work).encode()
        alive = [pid for pid in os.listdir("/proc") if pid.isdigit() and self.is_running(pid, work)]
        self.assertEqual(alive, [])

    @staticmethod
    def is_running(pid: str, work: bytes) -> bool:
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
            return Path(f"/proc/{pid}/cmdline").read_bytes().startswith(work) and state != "Z"
        except OSError:
            return False


class SizeLimitTest(ServiceTestCase):
    def test_a_sample_above_the_limit_is_skipped(self):
        self.karton.max_bytes = len(GOOD_INPUT) - 1
        with self.assertLogs(self.karton.log, level="WARNING") as captured:
            self.assertEqual(self.run_sample(GOOD_INPUT), [])
        self.assertIn("skipped", captured.output[0])


class BothTest(ServiceTestCase):
    def test_one_module_gives_a_config_a_tag_task_and_a_child(self):
        config_task, tag_task, child_task = self.run_sample(BOTH_INPUT)
        self.assertEqual(config_task.headers["type"], "config")
        self.assertEqual(config_task.headers["family"], "config:SyntheticBoth")
        self.assertEqual(config_task.get_payload("config")["http"][0]["uri"], "http://c2.example.test/both.php")
        self.assertNotIn("binaries", config_task.get_payload("config"))
        self.assertEqual(config_task.get_resource("parent").sha256, hashlib.sha256(BOTH_INPUT).hexdigest())
        self.assertEqual(tag_task.get_payload("tags"), ["packer:synthetic"])
        self.assertEqual((child_task.headers["type"], child_task.headers["kind"]), ("sample", "raw"))
        self.assertEqual(child_task.get_resource("sample").content, BOTH_CHILD)
        self.assertEqual(child_task.get_payload("extraction_level"), 1)

    def test_at_the_depth_limit_or_in_a_loop_the_config_is_still_sent_and_nothing_unpacked_is(self):
        for payload in ({"extraction_level": 3}, {"unpack_chain": [hashlib.sha256(BOTH_INPUT).hexdigest()]}):
            results = self.run_sample(BOTH_INPUT, **payload)
            self.assertEqual([task.headers["type"] for task in results], ["config"])


class UnpackTest(ServiceTestCase):
    modules = UNPACKERS

    def test_a_child_goes_back_as_a_raw_sample_and_the_parent_is_tagged(self):
        tag_task, child_task = self.run_sample(PACKED, properties={"k": "v"})  # no config task: only a verdict
        self.assertEqual(self.karton.library.parsers.keys(), {UNPACKER_ID})
        self.assertEqual((tag_task.headers["type"], tag_task.headers["stage"]), ("sample", "analyzed"))
        self.assertEqual(tag_task.get_payload("tags"), ["packer:toypack"])
        self.assertEqual((child_task.headers["type"], child_task.headers["kind"]), ("sample", "raw"))
        self.assertEqual(child_task.get_resource("sample").content, CHILD)
        self.assertEqual(child_task.get_resource("parent").sha256, hashlib.sha256(PACKED).hexdigest())
        self.assertEqual(
            (child_task.get_payload("extraction_level"), child_task.get_payload("unpack_chain")),
            (1, [hashlib.sha256(PACKED).hexdigest()]),
        )
        self.assertEqual(
            (child_task.get_payload("tags"), child_task.get_payload("properties")), (["unpacker:toypack"], {"k": "v"})
        )

    def test_depth_limit_and_loops_send_nothing(self):
        self.assertEqual(self.run_sample(PACKED, extraction_level=3), [])
        self.assertEqual(self.run_sample(PACKED, unpack_chain=[hashlib.sha256(PACKED).hexdigest()]), [])

    def test_a_child_that_is_an_ancestor_is_not_sent_again(self):
        self.assertEqual(self.run_sample(PACKED, unpack_chain=[hashlib.sha256(CHILD).hexdigest()]), [])

    def test_a_file_no_rule_matches_gives_nothing(self):
        self.assertEqual(self.run_sample(b"PLAINFILE " * 20), [])


class IdleTest(ServiceTestCase):
    modules = Path(tempfile.mkdtemp(prefix="empty-"))

    def test_empty_folders_load_nothing_and_skip_tasks(self):
        self.assertIsNone(self.karton.library)
        self.assertEqual(self.run_sample(GOOD_INPUT), [])
        self.assertTrue(service.READY_FILE.exists())


if __name__ == "__main__":
    unittest.main()
