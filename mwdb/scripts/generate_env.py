#!/usr/bin/env python3
"""Create the secret files of the stack with random values (mode 600). Never prints or reads a secret.

Usage:
    python3 -I scripts/generate_env.py [--dry-run]

Creates, in secrets/ next to compose.yaml, each file that does not exist yet:
    mwdb.env      MWDB and PostgreSQL secrets, admin login, base URL
    karton.env    MinIO and karton-redis secrets
    reporter.env  KARTON_MWDB_API_KEY, empty: `make reporter-key` (scripts/reporter_key.py) fills it

An existing file is never overwritten and never read. Exit codes: 0 done or dry-run, 2 usage.
"""
import argparse
import os
import secrets
import sys
from pathlib import Path

SECRETS_FOLDER = Path(__file__).resolve().parents[1] / "secrets"


def mwdb_lines() -> list[str]:
    """MWDB and PostgreSQL values (hex secrets: safe inside a URI)."""
    postgres_password = secrets.token_hex(24)
    return [
        "MWDB_BASE_URL=http://127.0.0.1:8081",
        "MWDB_ADMIN_LOGIN=admin",
        "MWDB_ADMIN_EMAIL=admin@mwdb.local",
        "# Initial admin password, used only when the database is first created.",
        f"MWDB_ADMIN_PASSWORD={secrets.token_urlsafe(24)}",
        f"MWDB_SECRET_KEY={secrets.token_hex(32)}",
        f"POSTGRES_PASSWORD={postgres_password}",
        f"MWDB_POSTGRES_URI=postgresql://mwdb:{postgres_password}@mwdb-postgres/mwdb",
    ]


def karton_lines() -> list[str]:
    """Karton secrets. The S3 key pair is the MinIO root pair (internal network only)."""
    access_key = "karton" + secrets.token_hex(4)
    secret_key = secrets.token_hex(24)
    return [
        f"MINIO_ROOT_USER={access_key}",
        f"MINIO_ROOT_PASSWORD={secret_key}",
        f"KARTON_S3_ACCESS_KEY={access_key}",
        f"KARTON_S3_SECRET_KEY={secret_key}",
        f"KARTON_REDIS_PASSWORD={secrets.token_hex(24)}",
    ]


def reporter_lines() -> list[str]:
    """The reporter file: the key is empty on purpose."""
    return ["# API key of the MWDB user of the reporter. Filled by `make reporter-key` (run by `make up-workers`).",
            "KARTON_MWDB_API_KEY="]


def write_private_file(target: Path, lines: list[str]) -> None:
    """Create the file exclusively, mode 600."""
    descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="write nothing")
    arguments = parser.parse_args()
    plan = {"mwdb.env": mwdb_lines, "karton.env": karton_lines, "reporter.env": reporter_lines}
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
