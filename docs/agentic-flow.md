# Agentic Flow: LangGraph Copilot with Approval Gate

This state diagram shows the LangGraph `IncidentCopilot` graph in `app/agent.py`. The graph gathers read-only evidence, scores up to three causes, sorts the timeline, and reaches a gate. Without a commander decision the run stops at the gate with status `awaiting_commander_decision` and records nothing; with a decision it goes to `record`, which stores the decision as approved-for-operator or rejected. Nothing is executed in either branch.

```mermaid
stateDiagram-v2
    [*] --> gather
    gather --> analyse: evidence from alarms, logs and traces
    analyse --> timeline: top causes with action ids
    timeline --> gate: events sorted by time
    gate --> await: no approval in state
    gate --> record: approval present
    await --> [*]: status awaiting_commander_decision
    record --> [*]: approved-for-operator or rejected
```
