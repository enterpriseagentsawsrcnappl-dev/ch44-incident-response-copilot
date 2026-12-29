"""HTTP API for the incident response copilot. Swagger UI at /docs, OpenAPI at /openapi.json.

The caller's role comes from the X-Role header set by the gateway, never from the body.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app.agent import IncidentCopilot, replay_score
from app.config import Settings, get_settings
from app.seed import seed
from app.store import Store, build_store
from app.tools import (add_timeline_event, authorize, gather_evidence, get_incident, list_incidents, postmortem)

app = FastAPI(
    title="Incident Response Copilot for Agent Operations (ch44)",
    version="0.1.0",
    description="Reads alarms, the last 30 minutes of logs and traces, proposes up to three causes with evidence, "
                "keeps a timeline, and drafts a postmortem. It is read-only: every action needs a commander decision. "
                "A LangGraph workflow holds the approval gate. PRD: PRD-CH44-INCIDENT-RESPONSE-COPILOT.",
)


class ErrorOut(BaseModel):
    code: str
    message: str


class IncidentOut(BaseModel):
    id: str
    service: str
    title: str
    detected_at: str


class EvidenceOut(BaseModel):
    alarms: list[str]
    logs: list[dict[str, Any]]
    traces: list[dict[str, Any]]


class CauseOut(BaseModel):
    cause_id: str
    title: str
    score: int
    evidence: list[str]
    proposed_action: str
    action_id: str


class EventIn(BaseModel):
    at: str = Field(pattern=r"^\d{2}:\d{2}$", examples=["10:14"])
    text: str = Field(min_length=3, max_length=300, examples=["Rollback started by on-call"])


class EventOut(BaseModel):
    at: str
    text: str


class AnalysisOut(BaseModel):
    incident_id: str
    status: str
    causes: list[CauseOut]
    timeline: list[EventOut]
    trace: list[str]


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]


class DecisionOut(BaseModel):
    incident_id: str
    action_id: str
    status: str
    trace: list[str]


class PostmortemOut(BaseModel):
    incident_id: str
    markdown: str


class ReplayOut(BaseModel):
    incidents: int
    hits: int
    rate: float
    rows: list[dict[str, Any]]


_state: dict[str, Any] = {}


def get_store() -> Store:
    return _state["store"]


def get_role(request: Request) -> str:
    role = request.headers.get("X-Role")
    if not role:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "X-Role header is required"})
    return role


def require(action: str):
    def check(role: str = Depends(get_role)) -> str:
        try:
            authorize(role, action)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": str(exc)}) from exc
        return role
    return check


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=404, detail={"code": "not_found", "message": f"{what} not found"})


@app.on_event("startup")
def startup() -> None:
    settings: Settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    _state["store"] = store
    _state["copilot"] = IncidentCopilot(store, settings)
    mcp_server.bind(store, settings)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=detail)


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, Any]:
    s = get_settings()
    return {"status": "ok", "evidence_source": s.evidence_source, "window_minutes": s.log_window_minutes}


@app.get("/v1/incidents", response_model=list[IncidentOut], tags=["incidents"], summary="List incidents",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def incidents(role: str = Depends(require("read"))) -> list[IncidentOut]:
    return [IncidentOut(id=i["id"], service=i["service"], title=i["title"], detected_at=i["detected_at"])
            for i in list_incidents(get_store())]


@app.get("/v1/incidents/{incident_id}/evidence", response_model=EvidenceOut, tags=["incidents"],
         summary="Alarms, the last 30 minutes of logs and traces (read-only)",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def evidence(incident_id: str, role: str = Depends(require("read"))) -> EvidenceOut:
    incident = get_incident(get_store(), incident_id)
    if incident is None:
        raise not_found("incident")
    return EvidenceOut(**gather_evidence(incident, get_settings().log_window_minutes))


@app.post("/v1/incidents/{incident_id}/analysis", response_model=AnalysisOut, status_code=201, tags=["analysis"],
          summary="Run the copilot workflow: up to three causes, timeline, and the approval gate",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def analyse(incident_id: str, role: str = Depends(require("analyse"))) -> AnalysisOut:
    state = _state["copilot"].run(role, incident_id)
    if state is None:
        raise not_found("incident")
    return AnalysisOut(incident_id=incident_id, status=state["status"], causes=[CauseOut(**c) for c in state["causes"]],
                       timeline=[EventOut(**e) for e in state["timeline"]], trace=state["trace"])


@app.post("/v1/incidents/{incident_id}/timeline-events", response_model=list[EventOut], status_code=201, tags=["timeline"],
          summary="Add a timeline event with its time (kept in order)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def add_event(incident_id: str, body: EventIn, role: str = Depends(require("timeline"))) -> list[EventOut]:
    incident = add_timeline_event(get_store(), role, incident_id, body.at, body.text)
    if incident is None:
        raise not_found("incident")
    return [EventOut(**e) for e in incident["events"]]


@app.post("/v1/incidents/{incident_id}/actions/{action_id}/decision", response_model=DecisionOut, tags=["analysis"],
          summary="Commander approves or rejects a proposed action (nothing is executed here)",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def decide(incident_id: str, action_id: str, body: DecisionIn, role: str = Depends(require("decide"))) -> DecisionOut:
    state = _state["copilot"].analyse_readonly(incident_id)
    if state is None or action_id not in {c["action_id"] for c in state["causes"]}:
        raise not_found("action")
    result = _state["copilot"].run(role, incident_id, {"action_id": action_id, "decision": body.decision, "role": role})
    return DecisionOut(incident_id=incident_id, action_id=action_id, status=result["status"], trace=result["trace"])


@app.get("/v1/incidents/{incident_id}/postmortem", response_model=PostmortemOut, tags=["postmortem"],
         summary="Draft postmortem: every proposal with evidence, timeline and decisions",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}, 404: {"model": ErrorOut}})
def draft_postmortem(incident_id: str, role: str = Depends(require("postmortem"))) -> PostmortemOut:
    state = _state["copilot"].analyse_readonly(incident_id)
    if state is None:
        raise not_found("incident")
    result = postmortem(get_store(), role, incident_id, state["causes"])
    return PostmortemOut(**result)


@app.get("/v1/replay/score", response_model=ReplayOut, tags=["evaluation"],
         summary="Replay the synthetic incidents and report how often the true cause is in the top three",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def replay(role: str = Depends(require("read"))) -> ReplayOut:
    return ReplayOut(**replay_score(get_store(), get_settings()))
