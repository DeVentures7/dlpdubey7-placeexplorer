from uuid import UUID

from fastapi.testclient import TestClient

from app.main import app


def test_middleware_adds_unique_request_ids():
    with TestClient(app) as client:
        response1 = client.get("/openapi.json")
        response2 = client.get("/openapi.json")

    assert response1.status_code == 200
    assert response2.status_code == 200

    request_id1 = response1.headers["X-Request-ID"]
    request_id2 = response2.headers["X-Request-ID"]

    # Both IDs should be valid UUIDs.
    UUID(request_id1)
    UUID(request_id2)

    # Each request should receive a different ID.
    assert request_id1 != request_id2