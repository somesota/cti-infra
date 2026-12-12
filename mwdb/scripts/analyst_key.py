#!/usr/bin/env python3
"""Create a non-admin MWDB account for the analyst's tools and put its API key in secrets/analyst.env.

Usage:
    python3 -I scripts/analyst_key.py [--renew]

For a client that reads and feeds MWDB from another machine, such as a cti-team workspace: it
should not work with the admin account. MWDB must be running (`make up`). The work is done inside
the `mwdb` container, with the admin account it already holds in its environment, so this script
reads no password:
  1. creates the user `analyst` if it does not exist;
  2. gives it only what an analysis needs: read every object and attribute, upload a file (also
     as the child of another), add a tag and a comment, ask for a re-analysis. It cannot remove
     anything, manage users or change the configuration;
  3. creates an API key named `cti-team-analyst` (an older key of that name is revoked);
  4. writes the key into secrets/analyst.env (mode 600). The key is never printed.

The last step is yours: copy the MWDB_API_KEY line of that file to the client. For a cti-team
workspace, into its secrets/cti-team.env, with MWDB_URL set to this server.

A file that already holds a key is kept, unless --renew is given.
If the admin password was changed in MWDB after the first start, this cannot log in: create the
user and the key by hand in MWDB (Settings, Access control) and skip this script.
Exit codes: 0 key present, 1 MWDB refused or is not running, 2 usage.
"""
import argparse
import os
import subprocess
import sys
from pathlib import Path

STACK = Path(__file__).resolve().parents[1]
TARGET = STACK / "secrets" / "analyst.env"
KEY_VARIABLE = "MWDB_API_KEY"

# Runs inside the mwdb container. Prints one line: "KEY <token>" or "ERROR <reason>".
IN_CONTAINER = r'''
import json, os, urllib.error, urllib.request

BASE = "http://127.0.0.1:8080/api"
USER = "analyst"
KEY_NAME = "cti-team-analyst"
# Read everything, add files, tags and comments, ask for a re-analysis. Nothing that removes or administers.
CAPABILITIES = ["access_all_objects", "reading_all_attributes", "adding_files", "adding_parents", "adding_tags",
                "adding_comments", "karton_reanalyze", "unlimited_requests"]


def call(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(BASE + path, method=method, data=data, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        return error.code, {}


def main():
    status, session = call("POST", "/auth/login", {"login": os.environ["MWDB_ADMIN_LOGIN"], "password": os.environ["MWDB_ADMIN_PASSWORD"]})
    if status != 200:
        return "ERROR the admin account of secrets/mwdb.env cannot log in (HTTP %d): was its password changed in MWDB?" % status
    token = session["token"]
    status, user = call("GET", "/user/" + USER, token=token)
    if status == 404:
        status, _ = call("POST", "/user/" + USER, {"email": USER + "@mwdb.local", "additional_info": "Analyst tools (cti-team), created by make analyst-key", "send_email": False}, token)
        if status != 200:
            return "ERROR could not create the user %s (HTTP %d)" % (USER, status)
        user = {}
    elif status != 200:
        return "ERROR could not read the user %s (HTTP %d)" % (USER, status)
    status, _ = call("PUT", "/group/" + USER, {"capabilities": CAPABILITIES}, token)
    if status != 200:
        return "ERROR could not set the capabilities of %s (HTTP %d)" % (USER, status)
    for key in user.get("api_keys", []):
        if key.get("name") == KEY_NAME:
            call("DELETE", "/api_key/" + key["id"], token=token)
    status, key = call("POST", "/user/%s/api_key" % USER, {"name": KEY_NAME}, token)
    if status != 200 or not key.get("token"):
        return "ERROR could not create the API key (HTTP %d)" % status
    return "KEY " + key["token"]


print(main())
'''


def has_key() -> bool:
    if not TARGET.is_file():
        return False
    for line in TARGET.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.partition("=")
        if separator and name.strip() == KEY_VARIABLE and value.strip():
            return True
    return False


def write_key(key: str) -> None:
    """Replace the key line (or add it), keep the rest, mode 600, atomically."""
    lines = TARGET.read_text(encoding="utf-8").splitlines() if TARGET.is_file() else []
    lines = [line for line in lines if line.partition("=")[0].strip() != KEY_VARIABLE]
    lines.append(f"{KEY_VARIABLE}={key}")
    TARGET.parent.mkdir(mode=0o700, exist_ok=True)
    temporary = TARGET.with_name(TARGET.name + ".new")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    os.replace(temporary, TARGET)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--renew", action="store_true", help="replace a key that is already in secrets/analyst.env")
    arguments = parser.parse_args()
    if has_key() and not arguments.renew:
        print(f"kept     {TARGET} (it holds a key)")
        return 0
    result = subprocess.run(
        ["docker", "compose", "exec", "-T", "mwdb", "python", "-c", IN_CONTAINER],
        cwd=STACK, capture_output=True, text=True, timeout=120,
    )
    answer = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    if answer.startswith("KEY ") and len(answer) > 4:
        write_key(answer[4:])
        print(f"created  the MWDB user analyst (not an admin), its capabilities and an API key in {TARGET} (mode 600)")
        print("next     copy its MWDB_API_KEY line to the client (a cti-team workspace: secrets/cti-team.env)")
        return 0
    reason = answer[6:] if answer.startswith("ERROR ") else "MWDB is not running or did not answer: run 'make up' first"
    print(f"error: {reason}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
