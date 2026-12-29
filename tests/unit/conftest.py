import pytest

from app.agent import IncidentCopilot
from app.config import Settings
from app.seed import seed
from app.store import MemoryStore


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s)
    return s


@pytest.fixture
def settings():
    return Settings(log_window_minutes=30, max_causes=3)


@pytest.fixture
def copilot(store, settings):
    return IncidentCopilot(store, settings)
