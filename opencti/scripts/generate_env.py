#!/usr/bin/env python3
"""Create secrets/opencti.env with random values (mode 600). Never prints or reads a secret.

Usage:
    python3 -I scripts/generate_env.py [--admin-email you@example.local] [--dry-run]

An existing file is never overwritten and never read. Exit codes: 0 done or dry-run, 2 usage.
"""
import argparse
import base64
import os
import secrets
import sys
import uuid
from pathlib import Path

TARGET = Path(__file__).resolve().parents[1] / "secrets" / "opencti.env"


def build_lines(admin_email: str) -> list[str]:
    """KEY=value lines with fresh random secrets."""
    return [
        f"OPENCTI_ADMIN_EMAIL={admin_email}",
        f"OPENCTI_ADMIN_PASSWORD={secrets.token_urlsafe(24)}",
        "# UUIDv4, used by the worker, the connectors and any API client.",
        f"OPENCTI_ADMIN_TOKEN={uuid.uuid4()}",
        "# Losing this key makes stored encrypted data unreadable: back this file up.",
        f"OPENCTI_ENCRYPTION_KEY={base64.b64encode(secrets.token_bytes(32)).decode()}",
        f"OPENCTI_HEALTHCHECK_ACCESS_KEY={secrets.token_hex(16)}",
        f"MINIO_ROOT_USER=opencti{secrets.token_hex(4)}",
        f"MINIO_ROOT_PASSWORD={secrets.token_urlsafe(24)}",
        f"RABBITMQ_DEFAULT_USER=opencti{secrets.token_hex(4)}",
        f"RABBITMQ_DEFAULT_PASS={secrets.token_urlsafe(24)}",
        f"CONNECTOR_MITRE_ID={uuid.uuid4()}",
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--admin-email", default="admin@opencti.local")
    parser.add_argument("--dry-run", action="store_true", help="write nothing")
    arguments = parser.parse_args()
    if TARGET.exists():
        print(f"kept     {TARGET} (exists, not read)")
        return 0
    if arguments.dry_run:
        print(f"would create {TARGET} (mode 600)")
        return 0
    TARGET.parent.mkdir(mode=0o700, exist_ok=True)
    descriptor = os.open(TARGET, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write("\n".join(build_lines(arguments.admin_email)) + "\n")
    print(f"created  {TARGET} (mode 600)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
