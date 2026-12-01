"""Reserve before transmission; uncertain billing retains the reservation rather than becoming free."""

import json
import math
import sqlite3
import uuid
from contextvars import ContextVar
from pathlib import Path

active_budget: ContextVar = ContextVar("dispute_experiment_budget", default=None)


class BudgetExceeded(RuntimeError):
    pass


class Budget:
    def __init__(self, path: Path, limit: float):
        if not math.isfinite(limit) or limit < 0:
            raise ValueError("Budget must be finite and nonnegative")
        self.path, self.limit = path, limit
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS requests(id TEXT PRIMARY KEY,model TEXT,reserved REAL,charged REAL)"
            )

    def reserve(self, config, body):
        if config.input_price is None or config.output_price is None:
            raise BudgetExceeded("Explicit prices required for budgeted requests")
        # Byte-token bound plus framing allowance is conservative for ordinary text requests.
        bound = len(json.dumps(body, ensure_ascii=False).encode()) + 4096
        amount = (bound * config.input_price + config.max_tokens * config.output_price) / 1e6
        ident = uuid.uuid4().hex
        with sqlite3.connect(self.path, timeout=10) as c:
            c.execute("BEGIN IMMEDIATE")
            used = c.execute(
                "SELECT coalesce(sum(coalesce(charged,reserved)),0) FROM requests"
            ).fetchone()[0]
            if used + amount > self.limit + 1e-12:
                raise BudgetExceeded("Request reservation would exceed experiment cap")
            c.execute("INSERT INTO requests VALUES(?,?,?,NULL)", (ident, config.model, amount))
        return ident

    def settle(self, ident, actual):
        if actual is None:
            return
        with sqlite3.connect(self.path) as c:
            reserved = c.execute("SELECT reserved FROM requests WHERE id=?", (ident,)).fetchone()[0]
            c.execute("UPDATE requests SET charged=? WHERE id=?", (actual, ident))
        if actual > reserved + 1e-12:
            raise BudgetExceeded("Provider usage exceeded reservation; stop and inspect billing")

    def report(self):
        with sqlite3.connect(self.path) as c:
            count, used, unknown = c.execute(
                "SELECT count(*),coalesce(sum(coalesce(charged,reserved)),0),sum(charged IS NULL) FROM requests"
            ).fetchone()
        return {
            "cap_usd": self.limit,
            "charged_or_reserved_usd": used,
            "requests": count,
            "uncertain_billing_requests": unknown or 0,
            "scope": "Token-price estimate; set a provider-side account limit too.",
        }


def budget_for_run(path, limit):
    import os

    if os.getenv("DISPUTE_SHARED_BUDGET") == "github":
        from .remote_budget import AllocatedGitHubBudget

        return AllocatedGitHubBudget(path, limit)
    return Budget(path, limit)
