"""Headless import/list for the existing user-authorized HueLoom SQLite database."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import discovery

# Refuse an unrelated SQLite database, even when it exists.
BUSINESS_TABLES = {
    "records": {"id", "rev", "kind", "data", "stamp"},
    "jobs": {"id", "state", "plan", "confirmed", "remote", "detail", "stamp"},
    "art": {"id", "job", "path", "status", "size", "info", "hash", "stamp"},
}
DISCOVERY_TABLES = {"discovery_runs", "discovery_candidates", "discovery_feedback"}
DISCOVERY_INDEXES = {"discovery_by_day", "discovery_runs_by_day",
                     "sqlite_autoindex_discovery_runs_1", "sqlite_autoindex_discovery_candidates_1",
                     "sqlite_autoindex_discovery_candidates_2", "sqlite_autoindex_discovery_feedback_1"}


def authorize(operation, name, detail, database, source):
    """Only candidate tables and their schema may be changed; deny trigger side effects."""
    if source is not None:
        return sqlite3.SQLITE_DENY
    if operation in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE):
        return sqlite3.SQLITE_OK if name in (DISCOVERY_TABLES - {"discovery_feedback"}) | {"sqlite_master"} else sqlite3.SQLITE_DENY
    if operation == sqlite3.SQLITE_CREATE_TABLE:
        return sqlite3.SQLITE_OK if name in DISCOVERY_TABLES else sqlite3.SQLITE_DENY
    if operation == sqlite3.SQLITE_CREATE_INDEX:
        return sqlite3.SQLITE_OK if name in DISCOVERY_INDEXES and detail in DISCOVERY_TABLES else sqlite3.SQLITE_DENY
    if operation in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ,
                     sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_TRANSACTION,
                     sqlite3.SQLITE_REINDEX):
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def run(db_path, operation, payload):
    """Reuse the same business logic/transaction without running studio.init or a worker."""
    path = Path(db_path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("Database must be an existing HueLoom SQLite file.")
    # Profile uses an actual read-only connection, never initializes a table or takes a write lock.
    profile = operation is discovery.read_feedback
    # mode=rw refuses a missing file even if it disappeared after the existence check.
    db = sqlite3.connect(path.as_uri() + ("?mode=ro" if profile else "?mode=rw"), uri=True, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("begin" if profile else "begin immediate")
            for table, required in BUSINESS_TABLES.items():
                kind = db.execute("select type from sqlite_master where name=?", (table,)).fetchone()
                actual = {row["name"] for row in db.execute(f"pragma table_info({table})")}
                if not kind or kind["type"] != "table" or not required <= actual:
                    raise ValueError("Database is not an initialized HueLoom studio database.")
            db.set_authorizer(authorize)
            return operation(db, payload)
    finally:
        db.close()


def read_payload(path):
    with Path(path).open("rb") as source:
        raw = source.read(discovery.MAX_PAYLOAD_BYTES + 1)
    if len(raw) > discovery.MAX_PAYLOAD_BYTES:
        raise ValueError("Candidate JSON exceeds 1 MiB.")
    return json.loads(raw.decode("utf-8"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Explicit existing HueLoom studio.sqlite path")
    sub = parser.add_subparsers(dest="command", required=True)
    importer = sub.add_parser("import", help="Import an authorized candidate JSON file")
    importer.add_argument("--file", required=True)
    listing = sub.add_parser("list", help="Read candidate receipt and list")
    listing.add_argument("--date")
    listing.add_argument("--group", choices=discovery.GROUPS)
    listing.add_argument("--category", choices=discovery.CATEGORIES)
    listing.add_argument("--status", choices=(*discovery.STATES, "all"), default="pending")
    profile = sub.add_parser("profile", help="Read explicit adoption/ignore feedback only (read-only)")
    profile.add_argument("--limit", type=int, default=200, help="Latest unique feedback items (1–1000)")
    args = parser.parse_args(argv)
    try:
        if args.command == "import":
            payload = read_payload(args.file)
            operation = discovery.import_candidates
        elif args.command == "profile":
            payload = {"limit": args.limit}
            operation = discovery.read_feedback
        else:
            payload = {key: getattr(args, key) for key in ("date", "group", "category", "status")
                       if getattr(args, key) is not None}
            operation = discovery.list_candidates
        result = run(args.db, operation, payload)
        # ASCII JSON remains machine-readable on Windows regardless of console code page.
        print(json.dumps(result, ensure_ascii=True, allow_nan=False))
        return 0
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
