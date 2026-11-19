"""Exercise queue API boundaries without depending on an external Redis process."""

from unittest.mock import Mock

import redis
from fastapi.testclient import TestClient

from dispute_evals import api


def test_enqueue_and_health_contract(monkeypatch):
    fake = Mock()
    monkeypatch.setattr(api, "connection", lambda: fake)
    with TestClient(api.app) as client:
        assert client.get("/health").json()["data"] == "synthetic_only"
        response = client.post(
            "/triage",
            json={
                "input": {
                    "case_id": "case-a",
                    "transaction_id": "txn-a",
                    "story": "An unrecognized purchase",
                }
            },
        )
        assert response.status_code == 202 and len(response.json()["job_id"]) == 32
        fake.eval.assert_called_once()


def test_unavailable_queue_is_not_reported_as_success(monkeypatch):
    fake = Mock()
    fake.ping.side_effect = redis.ConnectionError("private host details")
    monkeypatch.setattr(api, "connection", lambda: fake)
    with TestClient(api.app) as client:
        response = client.get("/health")
        assert response.status_code == 503 and "private" not in response.text
        assert client.get("/jobs/not-a-uuid").status_code == 404
