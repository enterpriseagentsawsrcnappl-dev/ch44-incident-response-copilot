"""MCP server exposing the read-only incident tools (Model Context Protocol, official Python SDK / FastMCP).

Run over stdio for an MCP client:  python -m app.mcp_server
Each tool takes `role`, which the host passes after its own check; `authorize` still applies.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP

from app.agent import IncidentCopilot
from app.config import Settings, get_settings
from app.seed import seed
from app.store import Store, build_store
from app.tools import authorize, gather_evidence, get_incident, list_incidents, postmortem

mcp = FastMCP("incident-response-copilot")
_store: Store | None = None
_copilot: IncidentCopilot | None = None


def bind(store: Store, settings: Settings | None = None) -> None:
    global _store, _copilot
    _store = store
    _copilot = IncidentCopilot(store, settings or get_settings())


def _s() -> Store:
    global _store
    if _store is None:
        store = build_store(get_settings().database_url)
        seed(store)
        bind(store)
    assert _store is not None
    return _store


def _c() -> IncidentCopilot:
    _s()
    assert _copilot is not None
    return _copilot


@mcp.tool(name="incidents.list")
def incidents_list(role: str) -> list[dict[str, Any]]:
    """List incidents. Requires read."""
    authorize(role, "read")
    return list_incidents(_s())


@mcp.tool(name="evidence.gather")
def evidence_gather(role: str, incident_id: str) -> dict[str, Any] | None:
    """Alarms, the last 30 minutes of logs and traces. Requires read."""
    authorize(role, "read")
    incident = get_incident(_s(), incident_id)
    return None if incident is None else gather_evidence(incident, get_settings().log_window_minutes)


@mcp.tool(name="analysis.run")
def analysis_run(role: str, incident_id: str) -> dict[str, Any] | None:
    """Run the copilot workflow up to the approval gate. Requires analyse."""
    state = _c().run(role, incident_id)
    return None if state is None else {"status": state["status"], "causes": state["causes"]}


@mcp.tool(name="postmortem.draft")
def postmortem_draft(role: str, incident_id: str) -> dict[str, Any] | None:
    """Draft a postmortem with proposals and evidence. Requires postmortem."""
    authorize(role, "postmortem")
    state = _c().analyse_readonly(incident_id)
    return None if state is None else postmortem(_s(), role, incident_id, state["causes"])


if __name__ == "__main__":
    mcp.run()
