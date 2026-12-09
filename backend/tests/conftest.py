"""Shared pytest fixtures for backend API tests."""

from collections.abc import Iterator

from fastapi.testclient import TestClient
import pytest

from backend.app.main import create_app


@pytest.fixture()
def client() -> Iterator[TestClient]:
    """Yield a TestClient with application lifespan enabled."""
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client
