import pytest

from app.agent import IncidentCopilot
from app.aws import copilot_role_policy
from app.seed import INCIDENTS, CAUSES
from app.tools import (READ_ONLY_ACTIONS, WRITE_VERBS, add_timeline_event, authorize, gather_evidence, get_logs,
                       mask, postmortem)
from app.llm import score_causes


def test_copilot_policy_document_has_no_write_action():
    actions = copilot_role_policy()["Statement"][0]["Action"]
    assert actions == list(READ_ONLY_ACTIONS)
    for action in actions:
        verb = action.split(":")[1]
        assert not any(verb.startswith(w) for w in WRITE_VERBS), action


def test_logs_outside_the_30_minute_window_are_not_used():
    incident = next(i for i in INCIDENTS if i["id"] == "INC-014")
    lines = [e["line"] for e in get_logs(incident, 30)]
    assert len(lines) == len(incident["logs"]) - 1  # the -45 minute line is dropped


def test_at_most_three_causes_are_proposed(store, copilot):
    state = copilot.analyse_readonly("INC-000")
    assert 1 <= len(state["causes"]) <= 3


def test_true_cause_is_top_for_a_known_incident(copilot):
    state = copilot.analyse_readonly("INC-000")
    assert state["causes"][0]["cause_id"] == INCIDENTS[0]["true_cause"]


def test_each_proposal_carries_its_evidence():
    causes = score_causes([{"offset_min": -5, "line": "connection pool exhausted on checkout"}], ["DbPoolSaturation-checkout"], 3)
    assert causes[0]["cause_id"] == "db_pool" and len(causes[0]["evidence"]) == 2


def test_timeline_events_are_kept_in_time_order_and_masked(store):
    add_timeline_event(store, "sre-responder", "INC-000", "10:30", "Mail ops@example.test about rollback")
    incident = store.get("incident", "INC-000")
    times = [e["at"] for e in incident["events"]]
    assert times == sorted(times) and all(e["at"] for e in incident["events"])
    assert "ops@example.test" not in str(incident["events"])


def test_postmortem_lists_every_proposal_and_its_evidence(store, copilot):
    state = copilot.analyse_readonly("INC-003")
    doc = postmortem(store, "auditor", "INC-003", state["causes"])["markdown"]
    for cause in state["causes"]:
        assert cause["title"] in doc
        for ev in cause["evidence"]:
            assert ev in doc


def test_mask_hides_email():
    assert mask("page ops@example.test") == "page [masked-email]"


def test_deny_by_default_for_roles_and_actions():
    with pytest.raises(PermissionError):
        authorize(None, "read")
    with pytest.raises(PermissionError):
        authorize("sre-responder", "decide")
    with pytest.raises(PermissionError):
        authorize("auditor", "analyse")


def test_every_cause_in_the_catalogue_has_an_action():
    assert all(spec["action"].endswith("(operator to apply)") for spec in CAUSES.values())


def test_gather_evidence_returns_alarms_logs_and_traces():
    ev = gather_evidence(INCIDENTS[1], 30)
    assert ev["alarms"] and ev["logs"] and ev["traces"]
