# Incident Response Copilot for Agent Operations (ch44)

A read-only copilot for an incident commander. For a service, it reads the alarms and the last 30 minutes
of logs and traces, proposes up to three likely causes with the evidence for each, keeps a timeline in time
order, and drafts a postmortem. It cannot act: each proposed action needs a commander decision, and the
decision is only recorded. The workflow is a LangGraph graph with that approval gate. All incidents are synthetic.

## Architecture

```
X-Role header ──> authorize(role, action)   deny by default
LangGraph IncidentCopilot (app/agent.py)
  START -> gather (alarms, logs in the last 30 min, traces; read-only)
        -> analyse (score_causes: top 3 with evidence and proposed action)
        -> timeline (events in time order)
        -> gate
             no decision  -> END  (status: awaiting_commander_decision; nothing recorded)
             decision     -> record (approved-for-operator | rejected) -> END
tools.py: read-only evidence functions, add_timeline_event, record_decision, postmortem
llm.py: deterministic cause scorer over log patterns and alarm names (no LLM adapter)
aws.py (not used by tests): CloudWatch alarms, CloudWatch Logs, and the copilot's read-only policy document
Store: MemoryStore (tests) / PostgresStore (compose); incidents, timeline events, decisions
```

The copilot never executes a proposed action. The IAM-style policy document in `app/aws.py` contains only
read actions, and a unit test checks that no action has a write verb.

## Endpoints

Swagger UI: http://localhost:19044/docs (OpenAPI at `/openapi.json`). All routes except health need `X-Role`.

| Method | Path | Role | Purpose |
|---|---|---|---|
| GET | `/health/live`, `/health/ready` | none | probes |
| GET | `/v1/incidents` | read | list incidents |
| GET | `/v1/incidents/{id}/evidence` | read | alarms, logs from the last 30 minutes, traces |
| POST | `/v1/incidents/{id}/analysis` | analyse | run the workflow: up to 3 causes, timeline, gate (201) |
| POST | `/v1/incidents/{id}/timeline-events` | timeline | add an event with its time (422 without a time) |
| POST | `/v1/incidents/{id}/actions/{action_id}/decision` | decide | commander approves or rejects a proposed action |
| GET | `/v1/incidents/{id}/postmortem` | postmortem | draft postmortem: proposals, evidence, timeline, decisions |
| GET | `/v1/replay/score` | read | replay all incidents and report how often the true cause is in the top three |

Roles: `sre-responder` (read, timeline, analyse), `incident-commander` (read, analyse, decide, postmortem),
`auditor` (read, postmortem). Errors use `{"code", "message"}`.

## MCP tools

`python -m app.mcp_server` (stdio). Each tool takes `role`.

| Tool | Permission | Purpose |
|---|---|---|
| `incidents.list` | read | list incidents |
| `evidence.gather` | read | alarms, logs in the window, traces |
| `analysis.run` | analyse | workflow up to the approval gate |
| `postmortem.draft` | postmortem | postmortem draft |

## Architecture and flow diagrams

Short forms are below. Full versions are in `docs/`.

```mermaid
flowchart LR
    Client["HTTP client"] --> API["app/main.py routes"]
    Host["MCP host"] --> MCP["app/mcp_server.py tools"]
    API --> Copilot["app/agent.py IncidentCopilot"]
    MCP --> Copilot
    Copilot --> Tools["app/tools.py evidence and decisions"]
    Tools --> Store["app/store.py Store"]
```

```mermaid
sequenceDiagram
    participant C as Client
    participant API as app/main.py
    participant G as IncidentCopilot
    participant S as Store
    C->>API: POST /v1/incidents/{id}/analysis
    API->>G: run(role, incident_id)
    G->>S: read evidence and events
    G-->>API: causes, timeline, awaiting_commander_decision
    API-->>C: 201 AnalysisOut
```

```mermaid
stateDiagram-v2
    [*] --> gather
    gather --> analyse
    analyse --> timeline
    timeline --> gate
    gate --> await: no decision
    gate --> record: decision present
    await --> [*]
    record --> [*]
```

```mermaid
sequenceDiagram
    participant Host as MCP host
    participant Srv as app/mcp_server.py
    participant G as IncidentCopilot
    Host->>Srv: analysis.run (role, incident_id)
    Srv->>G: run(role, incident_id), needs analyse
    G-->>Srv: state at the approval gate
    Srv-->>Host: status awaiting_commander_decision
```

- [Architecture](docs/architecture.md)
- [Request flow](docs/request-flow.md)
- [Agentic flow](docs/agentic-flow.md)
- [MCP and agent invocations](docs/mcp-agent-invocations.md)

## Run with Docker Compose

```
docker compose up --build
curl -H 'X-Role: auditor' http://localhost:19044/v1/replay/score
curl -X POST -H 'X-Role: sre-responder' http://localhost:19044/v1/incidents/INC-001/analysis
```

Postgres (pgvector image; no vector columns are needed) listens on port 25044. The demo database
password in `docker-compose.yml` is local only.

## Tests

```
python -m pytest -q tests/unit --cov=app --cov-report=term
```

Measured: **33 passed**. Line coverage of `app/`: **88%** overall; **90%** excluding `app/aws.py`
(AWS adapters, excluded by convention; `copilot_role_policy` is tested).

Acceptance criteria covered by tests:
- on 15 replayed incidents the true cause is in the top three for at least 70% (`test_replay_of_fifteen_incidents_has_true_cause_in_top_three_at_least_70_percent`).
  These incidents are synthetic and were written with clear signals, so this checks the code path, not real-world accuracy.
- copilot has no write permission (`test_copilot_policy_document_has_no_write_action`)
- timeline has every event with a timestamp (`test_timeline_events_are_kept_in_time_order_and_masked`, API 422 test)
- postmortem draft lists every proposal and its evidence (`test_postmortem_lists_every_proposal_and_its_evidence`)
- safety: the workflow stops at the gate without a decision; only the commander can decide; logs outside the 30-minute window are not used; at most three causes; e-mail addresses masked

## Docker verification (measured)

- `GET /health/live` returned `{"status":"ok"}`.
- `POST /v1/incidents/INC-001/analysis` (sre-responder) returned 201 with status `awaiting_commander_decision` and a proposed cause (`bad_deploy`) with its log and alarm evidence.
- A decision by `sre-responder` returned 403; the same decision by `incident-commander` returned `approved-for-operator`.
- `GET /v1/replay/score` (auditor) returned 15 of 15 incidents with the true cause in the top three (rate 1.0). As noted above, these synthetic incidents have clear signals.
- `GET /v1/incidents/INC-001/postmortem` (auditor) returned the timeline, proposals and evidence.

## Not exercised

- `app/aws.py`: CloudWatch alarms, CloudWatch Logs and X-Ray are not called by tests (no AWS credentials); the offline evidence is the synthetic replay.
- AWS Systems Manager Incident Manager (timeline), Amazon DynamoDB (timeline store), AWS Lambda (read tools) and Amazon Bedrock (analysis) are not called in code.
- The analyser is rule-based, so the replay score says nothing about accuracy on real incidents.
- Replays of live incidents and the postmortem review by people (acceptance on real data).
