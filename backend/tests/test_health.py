"""API smoke tests for Milestone 1 health endpoint."""

from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoint() -> None:
    client = TestClient(app)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "engine": "NovaLang",
        "language": "LensC",
        "version": "0.1.0",
    }
