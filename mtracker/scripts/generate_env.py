#!/usr/bin/env python3
"""Create the secret files of the stack (mode 600). Never prints or reads a secret.

Usage:
    python3 -I scripts/generate_env.py [--dry-run]

Creates, in secrets/ next to compose.yaml, each file that does not exist yet:
    db.env       PostgreSQL password and the database URL of mtracker, random
    mwdb.env     MWDB_TOKEN, empty: the API key of the MWDB user of mtracker, written by hand (README, section 2.1)
    proxies.env  the proxy file, without proxy: the SOCKS5 proxies the tracker may use (README, section 2.2)

An existing file is never overwritten and never read. Exit codes: 0 done or dry-run, 2 usage.
"""
import argparse
import os
import secrets
import sys
from pathlib import Path

SECRETS_FOLDER = Path(__file__).resolve().parents[1] / "secrets"


def db_lines() -> list[str]:
    """PostgreSQL values (hex secret: safe inside a URL)."""
    password = secrets.token_hex(24)
    return [
        f"POSTGRES_PASSWORD={password}",
        f"DATABASE_URL=postgresql://mtracker:{password}@mtracker-postgres:5432/mtracker",
    ]


def mwdb_lines() -> list[str]:
    """The MWDB file: the key is empty on purpose."""
    return [
        "# API key of the MWDB user of mtracker (README, section 2.1). After a change: make up",
        "MWDB_TOKEN=",
    ]


def proxies_lines() -> list[str]:
    """The proxy file: no proxy on purpose, so the tracker has no way out until one is written."""
    return [
        "# SOCKS5 proxies the tracker may use. One line per proxy; <CC> is the two-letter country shown for it.",
        "#   PROXY_<CC>=host:port",
        "#   PROXY_<CC>=username:password@host:port",
        "#   PROXY_<CC>_<NAME>=...        a second proxy of the same country",
        "# Put a value that contains $ or # in single quotes. After a change: make proxies",
        "# mtracker creates one bot per country for each configuration: one line is enough to start.",
    ]


def write_private_file(target: Path, lines: list[str]) -> None:
    """Create the file exclusively, mode 600."""
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="write nothing")
    arguments = parser.parse_args()
    plan = {"db.env": db_lines, "mwdb.env": mwdb_lines, "proxies.env": proxies_lines}
    SECRETS_FOLDER.mkdir(mode=0o700, exist_ok=True)
    for name, build_lines in plan.items():
        target = SECRETS_FOLDER / name
        if target.exists():
            print(f"kept     {target} (exists, not read)")
        elif arguments.dry_run:
            print(f"would create {target} (mode 600)")
        else:
            write_private_file(target, build_lines())
            print(f"created  {target} (mode 600)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
