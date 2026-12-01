"""Persist request reservations before paid calls; failed writes prevent transmission."""

import base64
import json
import math
import os
import uuid

import httpx

from .spend import BudgetExceeded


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
            "requests": len(data["requests"]),
            "uncertain_billing_requests": sum(r["charged"] is None for r in data["requests"]),
            "scope": "Shared Actions evaluations and judges; provider account limit is the final billing safeguard",
        }
