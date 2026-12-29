"""Incident response copilot as a LangGraph workflow with a commander approval gate.

Graph: gather (read-only evidence, last N minutes) -> analyse (top causes with evidence and proposed actions)
-> timeline (sorted events) -> gate. Without a commander decision the run stops at `await` and nothing is
recorded. With a decision, `record` stores it. Nothing is executed: the copilot has no write permission.
"""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.config import Settings
from app.llm import score_causes
from app.store import Store
from app.tools import authorize, gather_evidence, get_incident, list_incidents, record_decision


class CopilotState(TypedDict, total=False):
    incident_id: str
    evidence: dict[str, Any]
    causes: list[dict[str, Any]]
    timeline: list[dict[str, Any]]
    approval: dict[str, Any] | None
    status: str
    trace: list[str]


class IncidentCopilot:
    def __init__(self, store: Store, settings: Settings) -> None:
        self._store = store
        self._settings = settings
        self._graph = self._build()

    def _build(self):
        graph = StateGraph(CopilotState)
        graph.add_node("gather", self._gather)
        graph.add_node("analyse", self._analyse)
        graph.add_node("timeline", self._timeline)
        graph.add_node("gate", self._gate)
        graph.add_node("record", self._record)
        graph.add_edge(START, "gather")
        graph.add_edge("gather", "analyse")
        graph.add_edge("analyse", "timeline")
        graph.add_edge("timeline", "gate")
        graph.add_conditional_edges("gate", lambda s: "record" if s.get("approval") else "await", {"record": "record", "await": END})
        graph.add_edge("record", END)
        return graph.compile()

    def _gather(self, state: CopilotState) -> dict[str, Any]:
        incident = get_incident(self._store, state["incident_id"])
        evidence = gather_evidence(incident, self._settings.log_window_minutes)
        return {"evidence": evidence, "trace": [*state.get("trace", []), f"gathered:{len(evidence['logs'])}_log_lines"]}

    def _analyse(self, state: CopilotState) -> dict[str, Any]:
        ev = state["evidence"]
        causes = score_causes(ev["logs"], ev["alarms"], self._settings.max_causes)
        for cause in causes:
            cause["action_id"] = f"{state['incident_id']}:{cause['cause_id']}"
        return {"causes": causes, "trace": [*state["trace"], f"causes:{len(causes)}"]}

    def _timeline(self, state: CopilotState) -> dict[str, Any]:
        incident = get_incident(self._store, state["incident_id"])
        timeline = sorted(incident["events"], key=lambda e: e["at"])
        return {"timeline": timeline, "trace": [*state["trace"], f"timeline:{len(timeline)}"]}

    def _gate(self, state: CopilotState) -> dict[str, Any]:
        status = "awaiting_commander_decision" if not state.get("approval") else state.get("status", "")
        return {"status": status, "trace": [*state["trace"], "gate"]}

    def _record(self, state: CopilotState) -> dict[str, Any]:
        approval = state["approval"]
        decision = approval["decision"]
        status = "approved-for-operator" if decision == "approve" else "rejected"
        record_decision(self._store, approval["role"], state["incident_id"], approval["action_id"], decision, status)
        return {"status": status, "trace": [*state["trace"], f"recorded:{decision}"]}

    def run(self, role: str, incident_id: str, approval: dict[str, Any] | None = None) -> CopilotState | None:
        """Run the workflow for a caller. The caller needs the analyse permission."""
        authorize(role, "analyse")
        return self.analyse_readonly(incident_id, approval)

    def analyse_readonly(self, incident_id: str, approval: dict[str, Any] | None = None) -> CopilotState | None:
        """Run the same read-only workflow. Routes and tools check their own permission before calling this."""
        if get_incident(self._store, incident_id) is None:
            return None
        return self._graph.invoke({"incident_id": incident_id, "approval": approval, "trace": []})


def replay_score(store: Store, settings: Settings) -> dict[str, Any]:
    """Replay every stored incident and check whether the true cause is in the top proposals."""
    copilot = IncidentCopilot(store, settings)
    hits = 0
    rows = []
    incidents = list_incidents(store)
    for incident in incidents:
        result = copilot.analyse_readonly(incident["id"])
        top = [c["cause_id"] for c in result["causes"]]
        hit = incident["true_cause"] in top
        hits += hit
        rows.append({"incident_id": incident["id"], "true_cause": incident["true_cause"], "top": top, "hit": hit})
    return {"incidents": len(incidents), "hits": hits, "rate": round(hits / len(incidents), 3), "rows": rows}
