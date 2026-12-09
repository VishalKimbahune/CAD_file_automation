"""Tests for root, health, system info, and settings behavior."""

import platform

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.main import create_app


def test_root_endpoint(client: TestClient) -> None:
    """Verify GET / returns expected API metadata."""
    response = client.get("/")

    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "CAD_file_automation"
    assert payload["version"] == "0.1.0"
    assert isinstance(payload["description"], str)
    assert payload["description"]
    assert payload["docs_url"] == "/docs"
    assert payload["health_url"] == "/health"


def test_health_endpoint(client: TestClient) -> None:
    """Verify GET /health returns healthy application status."""
    response = client.get("/health")

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["version"] == "0.1.0"
    assert payload["environment"] == "development"


def test_system_info_endpoint(client: TestClient) -> None:
    """Verify GET /api/v1/system/info returns safe runtime metadata."""
    response = client.get("/api/v1/system/info")

    assert response.status_code == 200
    payload = response.json()
    assert set(payload.keys()) == {
        "application",
        "version",
        "environment",
        "python_version",
        "platform",
    }
    assert payload["application"] == "CAD_file_automation"
    assert payload["version"] == "0.1.0"
    assert payload["environment"] == "development"
    assert payload["python_version"] == platform.python_version()
    assert platform.system() in payload["platform"]


def test_swagger_docs_and_openapi_available(client: TestClient) -> None:
    """Verify Swagger UI and OpenAPI schema endpoints load cleanly."""
    docs_response = client.get("/docs")
    assert docs_response.status_code == 200

    openapi_response = client.get("/openapi.json")
    assert openapi_response.status_code == 200
    paths = openapi_response.json()["paths"]
    assert "/" in paths
    assert "/health" in paths
    assert "/api/v1/system/info" in paths


def test_cors_and_settings_allowed_origins() -> None:
    """Verify allowed_origins supports comma-separated strings and CORS headers."""
    settings = Settings(allowed_origins="http://localhost:3000, https://example.test")
    assert settings.allowed_origins == ["http://localhost:3000", "https://example.test"]

    custom_app = create_app(settings=settings)
    with TestClient(custom_app) as test_client:
        response = test_client.get(
            "/health",
            headers={"Origin": "http://localhost:3000"},
        )
        assert response.status_code == 200
        assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
