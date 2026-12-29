# Architecture: Incident Response Copilot

This diagram shows the FastAPI routes in `app/main.py` and the MCP server in `app/mcp_server.py`, both of which run the LangGraph `IncidentCopilot` in `app/agent.py` over the read-only evidence and timeline functions in `app/tools.py`. The rule-based cause scorer in `app/llm.py` is the only analyser, and it is local. The CloudWatch and X-Ray adapters in `app/aws.py` are an AWS stand-in: no running code calls them, and the one test that imports them only checks that the copilot policy document has no write action.

```mermaid
flowchart LR
    Client["HTTP client (X-Role header)"] --> API["app/main.py FastAPI routes"]
    MCPHost["MCP host (stdio)"] --> MCP["app/mcp_server.py FastMCP tools"]
    API --> Copilot["app/agent.py IncidentCopilot (LangGraph)"]
    MCP --> Copilot
    API --> Tools["app/tools.py evidence, timeline, decision, postmortem"]
    MCP --> Tools
    Copilot --> Tools
    Copilot --> LLM["app/llm.py score_causes (rule-based)"]
    Tools --> Store["app/store.py Store (MemoryStore or PostgresStore)"]
    Seed["app/seed.py synthetic incidents"] --> Store
    Tests["tests/unit/test_tools.py"] -. "checks policy document only" .-> AWS["app/aws.py copilot_role_policy, CloudWatch and X-Ray stand-ins"]
```
