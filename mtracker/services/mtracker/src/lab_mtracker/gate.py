"""The gate: the tracker's only way out. Standard library only.

The tracker runs on a network with no route to the outside. The gate is on that network and on the egress network.
For each proxy of the proxy file it listens on one port and forwards each connection, byte for byte, to that
SOCKS5 proxy and to nothing else. It never parses the stream: the SOCKS5 exchange, including its username and
password, is between the module and the proxy.

The proxy file (secrets/proxies.env) reaches the gate as environment variables, one per proxy:
    PROXY_<CC>=host:port                        <CC>: two letters, the country mtracker shows for the proxy
    PROXY_<CC>=username:password@host:port
    PROXY_<CC>_<NAME>=...                       a second proxy of the same country
Ports are given in the order of the variable names, from 1080.

It also serves the list mtracker reads (PROXY_METHOD=url): the same proxies with the gate as host and port.
    GET /proxies.json   [{"id", "host", "port", "country", "username", "password", "is_alive"}]
    GET /healthz        ok

The variables are read once at start: `make proxies` restarts the gate after a change.
"""
import asyncio
import json
import os
import re
import sys

GATE_HOST = os.environ.get("GATE_HOSTNAME", "mtracker-gate")
BASE_PORT = 1080
LIST_PORT = 8000
MAX_ROUTES = 64
CONNECT_TIMEOUT = 10
VARIABLE = re.compile(r"^PROXY_([A-Z]{2})(_[A-Z0-9_]+)?$")


def load_routes(environment) -> list[dict]:
    """Read and check the PROXY_* variables. Raises ValueError with the reason (never with a value: it may hold a password)."""
    routes = []
    for name in sorted(environment):
        match = VARIABLE.match(name)
        if not match:
            continue
        credentials, separator, address = environment[name].strip().rpartition("@")
        host, colon, port = address.rpartition(":")
        if not colon or not host or not port.isdigit() or not 0 < int(port) < 65536:
            raise ValueError(f"{name}: expected host:port or username:password@host:port")
        username, colon, password = credentials.partition(":")
        if separator and not (colon and username):
            raise ValueError(f"{name}: expected username:password before the @")
        routes.append({"name": name, "host": host.strip("[]"), "port": int(port), "country": match.group(1).lower(),
                       "username": username, "password": password})
    if len(routes) > MAX_ROUTES:
        raise ValueError(f"more than {MAX_ROUTES} proxies")
    return routes


def proxy_list(routes: list[dict]) -> list[dict]:
    """What mtracker sees: one entry per route, reached through the gate. is_alive: upstream ignores entries without it."""
    return [
        {"id": number, "host": GATE_HOST, "port": BASE_PORT + number, "country": route["country"],
         "username": route["username"], "password": route["password"], "is_alive": True}
        for number, route in enumerate(routes)
    ]


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError, OSError):
        pass
    finally:
        try:
            writer.close()
        except OSError:
            pass


async def join(a_reader, a_writer, b_reader, b_writer) -> None:
    """Copy both ways until one side closes, then close both."""
    tasks = [asyncio.create_task(pipe(a_reader, b_writer)), asyncio.create_task(pipe(b_reader, a_writer))]
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


def forwarder(number: int, route: dict):
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        target = f"{route['host']}:{route['port']}"
        try:
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection(route["host"], route["port"]), CONNECT_TIMEOUT
            )
        except (OSError, asyncio.TimeoutError) as error:
            print(f"route {number} ({route['country']}): cannot reach the proxy {target}: {error!r}", flush=True)
            writer.close()
            return
        print(f"route {number} ({route['country']}): connection forwarded to {target}", flush=True)
        await join(reader, writer, upstream_reader, upstream_writer)

    return handle


def list_server(routes: list[dict]):
    body = json.dumps(proxy_list(routes)).encode()

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request = await asyncio.wait_for(reader.readline(), 5)
            path = request.split()[1].decode("ascii", "replace") if len(request.split()) > 1 else ""
            if path == "/proxies.json":
                status, kind, payload = "200 OK", "application/json", body
            elif path == "/healthz":
                status, kind, payload = "200 OK", "text/plain", b"ok\n"
            else:
                status, kind, payload = "404 Not Found", "text/plain", b"not found\n"
            head = f"HTTP/1.1 {status}\r\nContent-Type: {kind}\r\nContent-Length: {len(payload)}\r\nConnection: close\r\n\r\n"
            writer.write(head.encode() + payload)
            await writer.drain()
        except (OSError, asyncio.TimeoutError):
            pass
        finally:
            writer.close()

    return handle


async def serve(routes: list[dict], bind: str = "0.0.0.0") -> None:
    servers = [await asyncio.start_server(list_server(routes), bind, LIST_PORT)]
    for number, route in enumerate(routes):
        servers.append(await asyncio.start_server(forwarder(number, route), bind, BASE_PORT + number))
        print(f"route {number}: port {BASE_PORT + number} -> {route['host']}:{route['port']} ({route['name']})", flush=True)
    if not routes:
        print("no proxy in the proxy file: the tracker has no way out", flush=True)
    await asyncio.gather(*(server.serve_forever() for server in servers))


def main(mode: str, arguments: list[str]) -> int:
    try:
        routes = load_routes(os.environ)
    except ValueError as error:
        print(f"error: proxy file: {error}", file=sys.stderr)
        return 1
    asyncio.run(serve(routes))
    return 0
