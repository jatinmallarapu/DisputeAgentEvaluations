"""Use parameterized SQLite reads; customer text cannot change transaction evidence."""

import json
import sqlite3
from pathlib import Path

from .models import Transaction


def initialize(path: Path = Path("runtime/transactions.sqlite")) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute(
            "CREATE TABLE IF NOT EXISTS transactions (id TEXT PRIMARY KEY, record TEXT NOT NULL)"
        )
        for line in Path("data/transactions.jsonl").read_text().splitlines():
            item = Transaction.model_validate_json(line)
            db.execute(
                "INSERT INTO transactions VALUES (?,?) ON CONFLICT(id) DO UPDATE SET record=excluded.record",
                (item.id, item.model_dump_json()),
            )


def lookup(ident: str, path: Path = Path("runtime/transactions.sqlite")) -> Transaction:
    # Read-only URI prevents an accidental empty database from being created on typo.
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3) as db:
        row = db.execute("SELECT record FROM transactions WHERE id=?", (ident,)).fetchone()
    if row is None:
        raise LookupError("Transaction not available")
    return Transaction.model_validate(json.loads(row[0]))
