"""A durable run envelope must bound local calls even if the worker disappears."""

import copy

import pytest

from dispute_evals import remote_budget
from dispute_evals.provider import ModelConfig
from dispute_evals.spend import BudgetExceeded


@pytest.fixture
def ledger(monkeypatch):
    state = {
        "cap_usd": 10,
        "requests": [{"id": "historic", "reserved": 1.0, "charged": None, "model": "fixture"}],
    }
    writes = []
    original = remote_budget.GitHubBudget

    class MemoryLedger(original):
        def __init__(self, limit):
            self.limit = limit

        def read(self):
            return copy.deepcopy(state), "sha"

        def write(self, data, sha):
            assert self.used(data) <= 10
            state.clear()
            state.update(copy.deepcopy(data))
            writes.append(copy.deepcopy(data))

    monkeypatch.setattr(remote_budget, "GitHubBudget", MemoryLedger)
    monkeypatch.setenv("DISPUTE_ALLOCATION_USD", "0.03")
    return state, writes


def test_250_calls_need_two_remote_writes_and_preserve_history(tmp_path, ledger):
    state, writes = ledger
    budget = remote_budget.AllocatedGitHubBudget(tmp_path / "local.sqlite", 10)
    config = ModelConfig("fixture", "https://example.com", input_price=0.02, output_price=0.20)
    for _ in range(250):
        ident = budget.reserve(config, {"messages": []})
        assert writes  # Durable envelope existed before any simulated model response.
        budget.settle(ident, 0.00002)
    assert len(writes) == 1
    report = budget.report()
    assert len(writes) == 2
    assert report["requests"] == 251
    assert report["run_requests"] == 250
    assert report["charged_or_reserved_usd"] == pytest.approx(1.005)
    assert report["uncertain_billing_requests"] == 1
    assert state["requests"][0]["charged"] is None
    budget.report()
    assert len(writes) == 2


def test_interrupted_worker_retains_full_allocation(tmp_path, ledger):
    state, _ = ledger
    budget = remote_budget.AllocatedGitHubBudget(tmp_path / "local.sqlite", 10)
    config = ModelConfig("fixture", "https://example.com", input_price=0.02, output_price=0.20)
    budget.reserve(config, {})
    assert state["requests"][-1]["charged"] is None
    assert remote_budget.GitHubBudget.used(state) == pytest.approx(1.03)
    assert budget.remote.report()["open_allocations"] == 1


def test_unknown_local_charge_is_retained_after_finalization(tmp_path, ledger):
    budget = remote_budget.AllocatedGitHubBudget(tmp_path / "local.sqlite", 10)
    config = ModelConfig("fixture", "https://example.com", input_price=0.02, output_price=0.20)
    ident = budget.reserve(config, {})
    budget.settle(ident, None)
    report = budget.report()
    assert report["charged_or_reserved_usd"] > 1
    assert report["uncertain_billing_requests"] == 2
    assert report["open_allocations"] == 0


def test_global_remaining_capacity_bounds_local_allocation(tmp_path, ledger):
    state, _ = ledger
    state["requests"][0]["reserved"] = 9.9999
    budget = remote_budget.AllocatedGitHubBudget(tmp_path / "local.sqlite", 10)
    config = ModelConfig("fixture", "https://example.com", input_price=100, output_price=100)
    with pytest.raises(BudgetExceeded):
        budget.reserve(config, {})
    assert budget.local.report()["requests"] == 0
    assert remote_budget.GitHubBudget.used(state) <= 10
    budget.report()
    assert remote_budget.GitHubBudget.used(state) == pytest.approx(9.9999)


def test_failed_global_write_prevents_local_request(tmp_path, ledger, monkeypatch):
    budget = remote_budget.AllocatedGitHubBudget(tmp_path / "local.sqlite", 10)

    def fail(*args):
        raise BudgetExceeded("Storage unavailable")

    monkeypatch.setattr(budget.remote, "write", fail)
    config = ModelConfig("fixture", "https://example.com", input_price=0.02, output_price=0.20)
    with pytest.raises(BudgetExceeded):
        budget.reserve(config, {})
    assert budget.ident is None
    assert budget.local.report()["requests"] == 0
