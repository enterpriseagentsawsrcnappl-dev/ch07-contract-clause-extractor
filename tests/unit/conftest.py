import pytest
from fastapi.testclient import TestClient

from app import main, mcp_server
from app.config import Settings
from app.llm import OfflineModel
from app.seed import seed
from app.store import MemoryStore


@pytest.fixture
def settings():
    return Settings(model_provider="offline")


@pytest.fixture
def store():
    s = MemoryStore()
    seed(s)
    return s


@pytest.fixture
def client(store, settings):
    main._state.update(store=store, settings=settings, model=OfflineModel())
    mcp_server.bind(store, OfflineModel(), settings)
    return TestClient(main.app)
