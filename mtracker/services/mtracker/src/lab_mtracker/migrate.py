"""Apply the upstream SQL migrations (db/*.sql of the pinned mtracker commit) that are not applied yet.

Upstream applies them by hand with psql. Here each file runs once, in name order, in its own transaction, and its
name is recorded in the table lab_migrations. Safe to run again: an applied file is skipped.
"""
import os
import sys
from pathlib import Path

import psycopg2

MIGRATIONS_DIR = Path(os.environ.get("MTRACKER_MIGRATIONS_DIR", "/opt/mtracker/db"))


def main(mode: str, arguments: list[str]) -> int:
    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        print(f"error: no migration in {MIGRATIONS_DIR}", file=sys.stderr)
        return 1
    connection = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute("CREATE TABLE IF NOT EXISTS lab_migrations (name TEXT PRIMARY KEY, applied TIMESTAMP DEFAULT now())")
            cursor.execute("SELECT name FROM lab_migrations")
            applied = {row[0] for row in cursor.fetchall()}
        for file in files:
            if file.name in applied:
                continue
            with connection, connection.cursor() as cursor:
                cursor.execute(file.read_text(encoding="utf-8"))
                cursor.execute("INSERT INTO lab_migrations(name) VALUES (%s)", (file.name,))
            print(f"applied  {file.name}")
        print(f"database up to date ({len(files)} migrations)")
    finally:
        connection.close()
    return 0
