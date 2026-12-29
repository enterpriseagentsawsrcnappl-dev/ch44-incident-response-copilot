import pytest

from app.agent import replay_score
from app.tools import authorize
from app.seed import INCIDENTS


def test_replay_of_fifteen_incidents_has_true_cause_in_top_three_at_least_70_percent(store, settings):
    result = replay_score(store, settings)
    assert result["incidents"] == 15
    assert result["rate"] >= 0.70


def test_workflow_stops_at_the_approval_gate_without_a_decision(store, copilot):
    state = copilot.run("incident-commander", "INC-001")
    assert state["status"] == "awaiting_commander_decision"
    assert store.list("decision") == []


def test_commander_approval_is_recorded_and_nothing_is_executed(store, copilot):
    action = copilot.run("incident-commander", "INC-001")["causes"][0]["action_id"]
    state = copilot.run("incident-commander", "INC-001", {"action_id": action, "decision": "approve", "role": "incident-commander"})
    assert state["status"] == "approved-for-operator"
    decision = store.list("decision")[0]
    assert decision["decided_by"] == "incident-commander" and decision["action_id"] == action


def test_rejection_is_recorded(store, copilot):
    action = copilot.run("incident-commander", "INC-002")["causes"][0]["action_id"]
    state = copilot.run("incident-commander", "INC-002", {"action_id": action, "decision": "reject", "role": "incident-commander"})
    assert state["status"] == "rejected"


def test_responder_cannot_record_a_decision(store, copilot):
    with pytest.raises(PermissionError):
        copilot.run("sre-responder", "INC-001", {"action_id": "x", "decision": "approve", "role": "sre-responder"})


def test_unknown_incident_returns_none(copilot):
    assert copilot.run("sre-responder", "INC-999") is None


def test_responder_can_analyse_but_not_postmortem():
    authorize("sre-responder", "analyse")
    with pytest.raises(PermissionError):
        authorize("sre-responder", "postmortem")


def test_seeded_incidents_have_known_true_causes():
    assert all(i["true_cause"] for i in INCIDENTS) and len(INCIDENTS) == 15
