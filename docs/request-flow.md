# Request Flow: Analysis and Commander Decision

This sequence follows two calls. The analysis call at `POST /v1/incidents/{id}/analysis` runs the LangGraph workflow up to the approval gate and returns causes and a timeline without recording anything. The decision call at `POST /v1/incidents/{id}/actions/{action_id}/decision` runs the same workflow again with the commander's decision, and only then does the workflow record it. A caller without the `decide` action gets 403 at the route, before the workflow runs.

```mermaid
sequenceDiagram
    participant Client as HTTP client
    participant API as app/main.py
    participant Copilot as IncidentCopilot
    participant Tools as app/tools.py
    participant Store as Store
    Client->>API: POST /v1/incidents/INC-001/analysis (sre-responder)
    API->>Copilot: run(role, incident_id), authorize analyse
    Copilot->>Tools: gather_evidence (alarms, logs in window, traces)
    Copilot->>Copilot: score_causes, top causes with action ids
    Copilot->>Store: read incident events for the timeline
    Copilot-->>API: status awaiting_commander_decision, causes, timeline
    API-->>Client: 201 AnalysisOut
    Client->>API: POST .../actions/{action_id}/decision (incident-commander)
    alt role lacks decide
        API-->>Client: 403 forbidden
    else allowed and action id is known
        API->>Copilot: run(role, incident_id, approval)
        Copilot->>Copilot: gather, analyse, timeline, gate with approval
        Copilot->>Tools: record_decision (authorize decide)
        Tools->>Store: put decision record
        Copilot-->>API: status approved-for-operator or rejected
        API-->>Client: 200 DecisionOut
    end
```
