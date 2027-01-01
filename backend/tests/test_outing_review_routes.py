from fastapi.testclient import TestClient

from app.main import app
from app.schemas.outing import Itinerary, OutingRequest


def test_review_resume_returns_pending_when_revision_pauses_again(monkeypatch):
    request = OutingRequest(destination="Pune, Maharashtra")
    itinerary = Itinerary(
        id="itinerary_test",
        title="Pune Morning",
        destination=request.destination,
        request=request,
        stops=[],
        total_duration_minutes=0,
    )

    class PausedGraph:
        async def ainvoke(self, command, config):
            return {
                "status": "itinerary_revised",
                "approval_status": "reject",
                "human_feedback": "Less walking",
                "itinerary": itinerary,
                "__interrupt__": ["review revised itinerary"],
            }

    with TestClient(app) as client:
        monkeypatch.setattr(app.state, "itinerary_graph", PausedGraph())
        response = client.post(
            "/api/plan/test-thread/review",
            json={"decision": "reject", "feedback": "Less walking"},
        )

    assert response.status_code == 200
    assert response.json()["threadId"] == "test-thread"
    assert response.json()["status"] == "pending_human_review"
    assert response.json()["approvalStatus"] == "pending"
    assert response.json()["humanFeedback"] == "Less walking"
    assert response.json()["itinerary"]["id"] == "itinerary_test"
