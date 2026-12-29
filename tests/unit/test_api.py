import pytest
from fastapi.testclient import TestClient

from app import main
from app.agent import IncidentCopilot
from app.config import Settings
from app.seed import seed
from app.store import MemoryStore

RESPONDER = {"X-Role": "sre-responder"}
COMMANDER = {"X-Role": "incident-commander"}
AUDITOR = {"X-Role": "auditor"}


@pytest.fixture
def client():
    store = MemoryStore()
    seed(store)
    settings = Settings()
    main._state["store"] = store
    main._state["copilot"] = IncidentCopilot(store, settings)
    return TestClient(main.app)


def test_health(client):
    assert client.get("/health/live").json() == {"status": "ok"}


def test_missing_role_is_unauthenticated(client):
    r = client.get("/v1/incidents")
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


def test_evidence_is_read_only_and_windowed(client):
    body = client.get("/v1/incidents/INC-014/evidence", headers=AUDITOR).json()
    assert body["alarms"] and all(e["offset_min"] >= -30 for e in body["logs"])


def test_analysis_waits_for_commander_and_returns_three_causes_at_most(client):
    r = client.post("/v1/incidents/INC-001/analysis", headers=RESPONDER)
    body = r.json()
    assert r.status_code == 201 and body["status"] == "awaiting_commander_decision" and len(body["causes"]) <= 3


def test_responder_cannot_decide(client):
    r = client.post("/v1/incidents/INC-001/actions/INC-001:x/decision", json={"decision": "approve"}, headers=RESPONDER)
    assert r.status_code == 403


def test_commander_decision_on_known_action(client):
    action = client.post("/v1/incidents/INC-001/analysis", headers=COMMANDER).json()["causes"][0]["action_id"]
    r = client.post(f"/v1/incidents/INC-001/actions/{action}/decision", json={"decision": "approve"}, headers=COMMANDER)
    assert r.status_code == 200 and r.json()["status"] == "approved-for-operator"


def test_decision_on_unknown_action_is_404(client):
    r = client.post("/v1/incidents/INC-001/actions/INC-001:nope/decision", json={"decision": "approve"}, headers=COMMANDER)
    assert r.status_code == 404


def test_timeline_event_needs_a_time_and_is_listed(client):
    assert client.post("/v1/incidents/INC-001/timeline-events", json={"text": "no time"}, headers=RESPONDER).status_code == 422
    r = client.post("/v1/incidents/INC-001/timeline-events", json={"at": "10:14", "text": "Rollback requested"}, headers=RESPONDER)
    assert r.status_code == 201 and any(e["text"] == "Rollback requested" for e in r.json())


def test_postmortem_for_auditor_and_denied_for_responder(client):
    assert client.get("/v1/incidents/INC-001/postmortem", headers=AUDITOR).status_code == 200
    assert client.get("/v1/incidents/INC-001/postmortem", headers=RESPONDER).status_code == 403


def test_replay_endpoint_reports_rate(client):
    body = client.get("/v1/replay/score", headers=AUDITOR).json()
    assert body["incidents"] == 15 and body["rate"] >= 0.7


def test_openapi_documents_routes(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/incidents", "/v1/incidents/{incident_id}/analysis", "/v1/replay/score"):
        assert "summary" in next(iter(spec["paths"][path].values()))
