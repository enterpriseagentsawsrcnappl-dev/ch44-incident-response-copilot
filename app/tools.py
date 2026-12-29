"""Read-only evidence tools, the analyser, the timeline and the postmortem draft.

The copilot holds no write permission: every evidence call is a read (see `READ_ONLY_ACTIONS`), and
actions are only proposed. Writes to our own store are timeline events, decisions and the postmortem.
"""

from __future__ import annotations

import re
from typing import Any

from app.store import Store

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
READ_ONLY_ACTIONS = (
    "logs:FilterLogEvents",
    "cloudwatch:DescribeAlarms",
    "xray:GetTraceSummaries",
    "ssm-incidents:ListTimelineEvents",
)
WRITE_VERBS = ("Create", "Delete", "Put", "Update", "Modify", "Tag", "Attach", "Detach", "Remove", "Start", "Stop",
               "Set", "Enable", "Disable", "Reboot", "Terminate", "Invoke", "Send", "Restart", "Scale")
ROLE_ACTIONS = {
    "sre-responder": {"read", "timeline", "analyse"},
    "incident-commander": {"read", "analyse", "decide", "postmortem"},
    "auditor": {"read", "postmortem"},
}


def authorize(role: str | None, action: str) -> None:
    """Deny by default: unknown roles and actions not granted to the role raise PermissionError."""
    if not role or action not in ROLE_ACTIONS.get(role, set()):
        raise PermissionError(f"role {role!r} may not {action}")


def mask(text: str) -> str:
    return EMAIL_RE.sub("[masked-email]", text)


def get_incident(store: Store, incident_id: str) -> dict[str, Any] | None:
    return store.get("incident", incident_id)


def list_incidents(store: Store) -> list[dict[str, Any]]:
    return sorted(store.list("incident"), key=lambda i: i["id"])


def get_alarms(incident: dict[str, Any]) -> list[str]:
    return list(incident["alarms"])


def get_logs(incident: dict[str, Any], window_minutes: int) -> list[dict[str, Any]]:
    """Log lines in the last `window_minutes` before detection (offsets are minutes relative to detection)."""
    return [{"offset_min": e["offset_min"], "line": mask(e["line"])}
            for e in incident["logs"] if e["offset_min"] >= -window_minutes]


def get_traces(incident: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(t) for t in incident["traces"]]


def gather_evidence(incident: dict[str, Any], window_minutes: int) -> dict[str, Any]:
    return {"alarms": get_alarms(incident), "logs": get_logs(incident, window_minutes), "traces": get_traces(incident)}


def add_timeline_event(store: Store, role: str, incident_id: str, at: str, text: str) -> dict[str, Any] | None:
    authorize(role, "timeline")
    incident = get_incident(store, incident_id)
    if incident is None:
        return None
    incident["events"] = sorted(incident["events"] + [{"at": at, "text": mask(text)[:300]}], key=lambda e: e["at"])
    store.put("incident", incident)
    return incident


def record_decision(store: Store, role: str, incident_id: str, action_id: str, decision: str, status: str) -> dict[str, Any]:
    authorize(role, "decide")
    return store.put("decision", {"id": f"{incident_id}|{action_id}", "incident_id": incident_id, "action_id": action_id,
                                  "decision": decision, "status": status, "decided_by": role})


def postmortem(store: Store, role: str, incident_id: str, causes: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Draft the postmortem: every proposal with its evidence, the timeline and the recorded decisions."""
    authorize(role, "postmortem")
    incident = get_incident(store, incident_id)
    if incident is None:
        return None
    decisions = [d for d in store.list("decision") if d["incident_id"] == incident_id]
    lines = [f"# Postmortem draft: {incident['title']} ({incident_id})", "", "## Timeline"]
    lines += [f"- {e['at']}: {e['text']}" for e in sorted(incident["events"], key=lambda e: e["at"])]
    lines += ["", "## Proposed causes"]
    for c in causes:
        lines.append(f"- {c['title']} (score {c['score']})")
        lines += [f"  - evidence: {ev}" for ev in c["evidence"]]
    lines += ["", "## Decisions"] + [f"- {d['action_id']}: {d['decision']} ({d['status']})" for d in decisions]
    return {"incident_id": incident_id, "markdown": "\n".join(lines)}
