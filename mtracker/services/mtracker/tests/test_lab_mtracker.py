"""Tests of the lab entry point, run inside the image without network: make test.

They cover what this stack adds to upstream mtracker: the gate (proxy file, list, forwarding), the lab SOCKS5 proxy
and fake C2, the checks made before a configuration is registered, and the result printer of `fetch`.
"""
import asyncio
import threading
import unittest
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

from lab_mtracker import ctl, fetch, gate, labnet, modules


class ProxyFile(unittest.TestCase):
    def test_reads_proxies_in_name_order(self):
        routes = gate.load_routes({
            "PROXY_PL": "198.51.100.7:1080",
            "PROXY_DE_BACKUP": "user:pa:ss@word@proxy.example:9050",
            "PATH": "/usr/bin", "PROXY_URL": "http://ignored", "PROXY_METHOD": "url", "PROXY_DEFAULT": "zz",
        })
        self.assertEqual([route["name"] for route in routes], ["PROXY_DE_BACKUP", "PROXY_PL"])
        self.assertEqual(routes[0], {"name": "PROXY_DE_BACKUP", "host": "proxy.example", "port": 9050, "country": "de",
                                     "username": "user", "password": "pa:ss@word"})
        self.assertEqual((routes[1]["host"], routes[1]["port"], routes[1]["username"]), ("198.51.100.7", 1080, ""))

    def test_refuses_a_bad_line_without_showing_its_value(self):
        for value in ("proxy.example", "proxy.example:0", "proxy.example:port", "secretpassword@proxy.example:1080", ":1080"):
            with self.assertRaises(ValueError) as caught:
                gate.load_routes({"PROXY_PL": value})
            self.assertIn("PROXY_PL", str(caught.exception))
            self.assertNotIn("secretpassword", str(caught.exception))

    def test_list_gives_the_gate_as_host(self):
        routes = gate.load_routes({"PROXY_PL": "u:p@198.51.100.7:1080", "PROXY_US": "203.0.113.9:1080"})
        entries = gate.proxy_list(routes)
        self.assertEqual([(entry["id"], entry["host"], entry["port"], entry["country"]) for entry in entries],
                         [(0, gate.GATE_HOST, 1080, "pl"), (1, gate.GATE_HOST, 1081, "us")])
        self.assertTrue(all(entry["is_alive"] for entry in entries))
        self.assertEqual((entries[0]["username"], entries[0]["password"]), ("u", "p"))


class Chain(unittest.TestCase):
    """client -> gate -> lab SOCKS5 proxy -> fake C2, all on loopback."""

    def test_checkin_through_gate_and_proxy(self):
        c2 = ThreadingHTTPServer(("127.0.0.1", 0), labnet.FakeC2)
        threading.Thread(target=c2.serve_forever, daemon=True).start()
        self.addCleanup(c2.server_close)
        self.addCleanup(c2.shutdown)

        async def scenario() -> bytes:
            socks = await asyncio.start_server(labnet.socks_client, "127.0.0.1", 0)
            route = {"name": "PROXY_ZZ", "host": "127.0.0.1", "port": socks.sockets[0].getsockname()[1], "country": "zz"}
            front = await asyncio.start_server(gate.forwarder(0, route), "127.0.0.1", 0)
            reader, writer = await asyncio.open_connection("127.0.0.1", front.sockets[0].getsockname()[1])
            writer.write(b"\x05\x01\x00")
            self.assertEqual(await reader.readexactly(2), b"\x05\x00")
            host = b"127.0.0.1"
            writer.write(b"\x05\x01\x00\x03" + bytes([len(host)]) + host + c2.server_address[1].to_bytes(2, "big"))
            self.assertEqual((await reader.readexactly(10))[:2], b"\x05\x00")
            writer.write(b"GET /checkin HTTP/1.0\r\n\r\n")
            answer = await asyncio.wait_for(reader.read(), 10)
            writer.close()
            for server in (front, socks):
                server.close()
            return answer

        answer = asyncio.run(scenario())
        self.assertIn(b"200", answer.splitlines()[0])
        self.assertTrue(answer.endswith(labnet.CHECKIN_ANSWER.encode()))

    def test_list_server(self):
        async def scenario() -> bytes:
            routes = gate.load_routes({"PROXY_PL": "198.51.100.7:1080"})
            server = await asyncio.start_server(gate.list_server(routes), "127.0.0.1", 0)
            reader, writer = await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1])
            writer.write(b"GET /proxies.json HTTP/1.1\r\n\r\n")
            answer = await asyncio.wait_for(reader.read(), 10)
            writer.close()
            server.close()
            return answer

        answer = asyncio.run(scenario())
        self.assertIn(b'"country": "pl"', answer)
        self.assertIn(b'"is_alive": true', answer)


class RegistrationChecks(unittest.TestCase):
    FAMILIES = {"danabot": SimpleNamespace(CRITICAL_PARAMS=["c2", "botnet"])}

    def problems(self, **values):
        defaults = {"type": "static", "family": "danabot", "config_dict": {"type": "danabot", "c2": ["192.0.2.1:443"], "botnet": "5"}}
        return ctl.check_config(SimpleNamespace(**{**defaults, **values}), self.FAMILIES)

    def test_accepts_a_matching_configuration(self):
        self.assertEqual(self.problems(), [])

    def test_reports_each_mismatch(self):
        self.assertIn("'dynamic'", self.problems(type="dynamic")[0])
        self.assertIn("no module", self.problems(family="config:other", config_dict={"type": "other"})[0])
        self.assertIn('"type"', self.problems(config_dict={"type": "other", "c2": [], "botnet": "5"})[0])
        self.assertIn("['botnet']", self.problems(config_dict={"type": "danabot", "c2": []})[0])

    def test_accepts_a_maco_configuration_of_the_mwdb_stack(self):
        self.assertEqual(self.problems(family="config:DanaBot", config_dict={"family": "DanaBot", "c2": [], "botnet": "5"}), [])
        self.assertIn("['botnet']", self.problems(family="config:DanaBot", config_dict={"family": "DanaBot", "c2": []})[0])

    def test_hash_argument(self):
        self.assertEqual(ctl.hash_argument(" " + "AB" * 32), "ab" * 32)
        for value in ("abc", "g" * 64, "ab" * 32 + "; id"):
            with self.assertRaises(Exception):
                ctl.hash_argument(value)


class ModuleOfAFamily(unittest.TestCase):
    NAMES = {"vidarstealer": 1, "Remus": 2, "dup": 3, "DUP": 4}

    def test_exact_text_wins_then_prefix_and_case_are_ignored(self):
        self.assertEqual(modules.module_name("vidarstealer", self.NAMES), "vidarstealer")
        self.assertEqual(modules.module_name("config:VidarStealer", self.NAMES), "vidarstealer")
        self.assertEqual(modules.module_name("REMUS", self.NAMES), "Remus")
        self.assertEqual(modules.module_name("DUP", self.NAMES), "DUP")

    def test_no_match(self):
        for family in ("config:Dup", "config:other", "other:vidarstealer", "", None, ["vidarstealer"]):
            self.assertIsNone(modules.module_name(family, self.NAMES), family)

    def test_family_map_answers_for_mwdb_families(self):
        available = modules.FamilyMap({"vidarstealer": "module"})
        self.assertIn("config:VidarStealer", available)
        self.assertEqual(available["config:VidarStealer"], "module")
        self.assertNotIn("config:other", available)
        with self.assertRaises(KeyError):
            available["config:other"]


class ResultPrinter(unittest.TestCase):
    def test_describes_nested_results(self):
        tree = {"object": "object", "children": [
            {"object": "binary", "name": "payload.exe", "data": "QUJD", "tags": ["drop"], "children": [
                {"object": "config", "config_type": "static", "config": {"type": "x"}, "tags": [], "children": []}]},
            {"object": "blob", "name": "commands", "blob_type": "dyn_cfg", "content": "one\ntwo", "tags": [], "children": []},
        ]}
        lines = fetch.describe(tree)
        self.assertEqual(lines[0], "binary 'payload.exe' 3 bytes tags=['drop']")
        self.assertTrue(lines[1].startswith("  config (static)"))
        self.assertEqual(lines[-2:], ["  | one", "  | two"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
