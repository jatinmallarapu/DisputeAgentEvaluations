"""Share the real tiny fraud artifact and a temporary transaction store across agent tests."""

import pytest

from dispute_evals.agent import Agent
from dispute_evals.store import initialize


@pytest.fixture(scope="session")
def agent(tmp_path_factory):
    database = tmp_path_factory.mktemp("transactions") / "test.sqlite"
    initialize(database)
    return Agent(database)
