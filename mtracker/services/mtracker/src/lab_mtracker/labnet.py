"""Local stand-ins for `make lab-test`: a SOCKS5 proxy and a fake C2. Standard library only, never used with a real C2.

lab-socks  SOCKS5 server, CONNECT only, no authentication (a username and password are accepted and ignored).
lab-c2     HTTP server: GET /checkin answers one line of text, as a C2 would answer a bot.
Both are on a network without route to the outside.
"""
import asyncio
import ipaddress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from lab_mtracker.gate import join

CHECKIN_ANSWER = "lab-c2 command: sleep 3600\n"


async def socks_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        version, method_count = await reader.readexactly(2)
        methods = await reader.readexactly(method_count)
        if version != 5:
            return
        if 0 in methods:
            writer.write(b"\x05\x00")
        elif 2 in methods:  # username and password: read them, accept anything
            writer.write(b"\x05\x02")
            await reader.readexactly(1)
            await reader.readexactly((await reader.readexactly(1))[0])
            await reader.readexactly((await reader.readexactly(1))[0])
            writer.write(b"\x01\x00")
        else:
            writer.write(b"\x05\xff")
            return
        version, command, _, address_type = await reader.readexactly(4)
        if address_type == 1:
            host = str(ipaddress.IPv4Address(await reader.readexactly(4)))
        elif address_type == 3:
            host = (await reader.readexactly((await reader.readexactly(1))[0])).decode("idna")
        elif address_type == 4:
            host = str(ipaddress.IPv6Address(await reader.readexactly(16)))
        else:
            return
        port = int.from_bytes(await reader.readexactly(2), "big")
        if command != 1:
            writer.write(b"\x05\x07\x00\x01" + bytes(6))
            return
        try:
            target_reader, target_writer = await asyncio.wait_for(asyncio.open_connection(host, port), 10)
        except (OSError, asyncio.TimeoutError):
            print(f"CONNECT {host}:{port} refused", flush=True)
            writer.write(b"\x05\x05\x00\x01" + bytes(6))
            return
        print(f"CONNECT {host}:{port}", flush=True)
        writer.write(b"\x05\x00\x00\x01" + bytes(6))
        await writer.drain()
        await join(reader, writer, target_reader, target_writer)
    except (asyncio.IncompleteReadError, OSError):
        pass
    finally:
        try:
            await writer.drain()
        except OSError:
            pass
        writer.close()


async def socks_server(bind: str = "0.0.0.0", port: int = 1080) -> None:
    server = await asyncio.start_server(socks_client, bind, port)
    print(f"lab-socks listening on {port}", flush=True)
    await server.serve_forever()


class FakeC2(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        found = self.path.split("?")[0] == "/checkin"
        body = CHECKIN_ANSWER.encode() if found else b"not found\n"
        self.send_response(200 if found else 404)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, pattern: str, *values) -> None:
        print(f"lab-c2 {self.client_address[0]} " + pattern % values, flush=True)


def main(mode: str, arguments: list[str]) -> int:
    if mode == "lab-socks":
        asyncio.run(socks_server())
    else:
        print("lab-c2 listening on 8080", flush=True)
        ThreadingHTTPServer(("0.0.0.0", 8080), FakeC2).serve_forever()
    return 0
