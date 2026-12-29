import asyncio

import pytest

from app import mcp_server


@pytest.fixture(autouse=True)
def bound(store, settings):
    mcp_server.bind(store, settings)


def test_mcp_server_exposes_the_four_incident_tools():
    names = {t.name for t in asyncio.run(mcp_server.mcp.list_tools())}
    assert names == {"incidents.list", "evidence.gather", "analysis.run", "postmortem.draft"}


def test_mcp_analysis_stops_at_gate():
    result = asyncio.run(mcp_server.mcp.call_tool("analysis.run", {"role": "sre-responder", "incident_id": "INC-004"}))
    assert "awaiting_commander_decision" in str(result)


def test_mcp_postmortem_denied_for_responder():
    with pytest.raises(Exception, match="may not postmortem"):
        asyncio.run(mcp_server.mcp.call_tool("postmortem.draft", {"role": "sre-responder", "incident_id": "INC-004"}))
