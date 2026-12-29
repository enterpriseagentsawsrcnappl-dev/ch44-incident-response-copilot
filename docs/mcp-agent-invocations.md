# MCP and Agent Invocations

This sequence shows how an MCP host calls the four tools in `app/mcp_server.py`. Read tools call `authorize(role, read)` first, `analysis.run` runs the LangGraph workflow up to the approval gate, and `postmortem.draft` checks the `postmortem` action before it reads the analysis. The decision step is not exposed as an MCP tool, so an MCP host cannot record a commander decision.

```mermaid
sequenceDiagram
    participant Host as "MCP host"
    participant Srv as "app/mcp_server.py FastMCP"
    participant Tools as "app/tools.py"
    participant Copilot as "IncidentCopilot"
    participant Store as "Store"
    Host->>Srv: incidents.list (role)
    Srv->>Tools: authorize(role, read), list_incidents
    Tools->>Store: incident records
    Srv-->>Host: incidents
    Host->>Srv: analysis.run (role, incident_id)
    Srv->>Copilot: run(role, incident_id)
    Copilot->>Copilot: authorize(role, analyse), gather, analyse, timeline, gate
    Srv-->>Host: state with status awaiting_commander_decision
    Host->>Srv: postmortem.draft (role, incident_id)
    Srv->>Tools: authorize(role, postmortem)
    alt role lacks postmortem
        Tools-->>Srv: PermissionError
        Srv-->>Host: tool error
    else allowed
        Srv->>Copilot: analyse_readonly(incident_id)
        Srv->>Tools: postmortem(store, role, incident_id, causes)
        Tools->>Store: read incident and decision records
        Srv-->>Host: draft postmortem
    end
```
