"""Persist request reservations before paid calls; failed writes prevent transmission."""

import base64
import json
import math
import os
import uuid

import httpx

from .spend import Budget, BudgetExceeded


class GitHubBudget:
    branch = "model-comparison-budget"
    ledger = "model-comparison-budget.json"

    def __init__(self, limit):
        if not math.isfinite(limit) or limit != 10:
            raise BudgetExceeded("Shared study cap must stay exactly $10")
        self.limit = limit
        self.repo = os.environ["GITHUB_REPOSITORY"]
        self.token = os.environ["GH_TOKEN"]
        self.ensure_branch()
        self.read()

    def api(self, method, path, body=None, missing=False):
        try:
            with httpx.Client(timeout=30, follow_redirects=False) as client:
                response = client.request(
                    method,
                    "https://api.github.com/repos/" + self.repo + path,
                    headers={
                        "Authorization": "Bearer " + self.token,
                        "Accept": "application/vnd.github+json",
                    },
                    json=body,
                )
            if missing and response.status_code == 404:
                return None
            response.raise_for_status()
            return response.json()
        except Exception:
            raise BudgetExceeded(
                "Shared budget storage unavailable; no paid request permitted"
            ) from None

    def ensure_branch(self):
        if self.api("GET", "/git/ref/heads/" + self.branch, missing=True) is None:
            head = self.api("GET", "/git/ref/heads/main")["object"]["sha"]
            self.api("POST", "/git/refs", {"ref": "refs/heads/" + self.branch, "sha": head})

    def read(self):
        entry = self.api("GET", "/contents/" + self.ledger + "?ref=" + self.branch, missing=True)
        if entry is None:
            # A missing ledger on an existing branch must not reset historic spend.
            history = self.api(
                "GET", "/commits?sha=" + self.branch + "&path=" + self.ledger + "&per_page=1"
            )
            if history:
                raise BudgetExceeded("Budget ledger was removed; refusing to reset spend")
            return {"cap_usd": 10, "requests": []}, None
        data = json.loads(base64.b64decode(entry["content"]))
        if data.get("cap_usd") != 10 or not isinstance(data.get("requests"), list):
            raise BudgetExceeded("Invalid shared ledger")
        ids = set()
        for row in data["requests"]:
            if not isinstance(row, dict) or row.get("id") in ids or not row.get("id"):
                raise BudgetExceeded("Invalid shared ledger request identity")
            ids.add(row["id"])
            values = [row.get("reserved")]
            if row.get("charged") is not None:
                values.append(row["charged"])
            if any(
                not isinstance(v, (int, float))
                or isinstance(v, bool)
                or not math.isfinite(v)
                or v < 0
                for v in values
            ):
                raise BudgetExceeded("Invalid shared ledger amount")
        return data, entry["sha"]

    def write(self, data, sha):
        body = {
            "message": "Record model study budget reservation",
            "branch": self.branch,
            "content": base64.b64encode(json.dumps(data, indent=2).encode()).decode(),
        }
        if sha:
            body["sha"] = sha
        # GitHub's SHA compare-and-swap also rejects competing writers.
        self.api("PUT", "/contents/" + self.ledger, body)

    @staticmethod
    def used(data):
        return sum(
            r["reserved"] if r["charged"] is None else r["charged"] for r in data["requests"]
        )

    def reserve(self, config, body):
        if config.input_price is None or config.output_price is None:
            raise BudgetExceeded("Explicit prices required")
        bound = len(json.dumps(body, ensure_ascii=False).encode()) + 4096
        amount = (bound * config.input_price + config.max_tokens * config.output_price) / 1e6
        data, sha = self.read()
        if self.used(data) + amount > self.limit:
            raise BudgetExceeded(
                "Next request would exceed $10 shared cap; stopped before transmission"
            )
        ident = uuid.uuid4().hex
        data["requests"].append(
            {
                "id": ident,
                "model": config.model,
                "reserved": amount,
                "charged": None,
                "run_id": os.getenv("GITHUB_RUN_ID"),
            }
        )
        self.write(data, sha)
        return ident

    def settle(self, ident, actual):
        if actual is None:
            return
        data, sha = self.read()
        row = next(r for r in data["requests"] if r["id"] == ident)
        row["charged"] = actual
        self.write(data, sha)
        if actual > row["reserved"] + 1e-12:
            raise BudgetExceeded("Billing exceeded reservation; stop and inspect provider usage")

    def report(self):
        data, _ = self.read()
        return {
            "cap_usd": 10,
            "charged_or_reserved_usd": self.used(data),
            "requests": sum(
                r.get("request_count", 0) if r.get("kind") == "allocation" else 1
                for r in data["requests"]
            ),
            "uncertain_billing_requests": sum(
                r.get("uncertain_requests", 0)
                if r.get("kind") == "allocation"
                else int(r["charged"] is None)
                for r in data["requests"]
            ),
            "open_allocations": sum(
                r.get("kind") == "allocation" and r["charged"] is None for r in data["requests"]
            ),
            "scope": "Shared Actions evaluations and judges; provider account limit is the final billing safeguard",
        }


class AllocatedGitHubBudget:
    """Reserve one bounded envelope globally, then enforce every call locally within it.

    A killed job retains the entire remote envelope; it never frees unrecorded spend.
    Only normal finalization releases unused capacity. Retries reserve each request separately.
    """

    def __init__(self, path, limit):
        amount = float(os.environ["DISPUTE_ALLOCATION_USD"])
        if not math.isfinite(amount) or amount <= 0 or amount > limit:
            raise BudgetExceeded("Invalid per-run budget allocation")
        self.remote = GitHubBudget(limit)
        self.amount = amount
        self.local = Budget(path, amount)
        if self.local.report()["requests"]:
            raise BudgetExceeded("Use a fresh local ledger for a new remote allocation")
        self.ident = None
        self.closed = False

    def allocate(self):
        data, sha = self.remote.read()
        stop_limit = float(os.getenv("DISPUTE_STUDY_STOP_USD", self.remote.limit))
        if not math.isfinite(stop_limit) or stop_limit <= 0 or stop_limit > self.remote.limit:
            raise BudgetExceeded("Invalid study stop limit")
        available = stop_limit - self.remote.used(data)
        if available <= 0:
            raise BudgetExceeded("Shared $10 cap exhausted; no request sent")
        self.amount = min(self.amount, available)
        self.local.limit = self.amount
        ident = uuid.uuid4().hex
        data["requests"].append(
            {
                "id": ident,
                "kind": "allocation",
                "model": "run-envelope",
                "reserved": self.amount,
                "charged": None,
                "request_count": 0,
                "uncertain_requests": 0,
                "run_id": os.getenv("GITHUB_RUN_ID"),
            }
        )
        self.remote.write(data, sha)
        self.ident = ident

    def reserve(self, config, body):
        if self.closed:
            raise BudgetExceeded("Allocation is already closed")
        if self.ident is None:
            self.allocate()  # Durable global cap reservation precedes the first model call.
        return self.local.reserve(config, body)

    def settle(self, ident, actual):
        self.local.settle(ident, actual)

    def report(self):
        local = self.local.report()
        if self.ident and not self.closed:
            data, sha = self.remote.read()
            row = next(r for r in data["requests"] if r["id"] == self.ident)
            row.update(
                {
                    "charged": local["charged_or_reserved_usd"],
                    "request_count": local["requests"],
                    "uncertain_requests": local["uncertain_billing_requests"],
                    "settlement_basis": "Actual known charges plus retained local reservations",
                }
            )
            self.remote.write(data, sha)
            self.closed = True
            if local["charged_or_reserved_usd"] > self.amount + 1e-12:
                raise BudgetExceeded("Provider billing exceeded the run envelope; stop")
        report = self.remote.report()
        report["run_allocation_usd"] = self.amount
        report["run_spend_or_reservations_usd"] = local["charged_or_reserved_usd"]
        report["run_requests"] = local["requests"]
        return report
