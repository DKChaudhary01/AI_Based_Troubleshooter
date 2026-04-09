from __future__ import annotations

import base64
import re
import time
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from actions import execute_action, public_action
from assistant import assistant_status, chat_reply, extract_error_text_from_image
from assistant_store import feedback_action, init_assistant_db, record_action_run
from fixes import build_fix_steps, resolve_fix_context
from rules import analyze_error_text
from store import (
    average_fix_time,
    clear_history,
    critical_count,
    delete_analysis,
    fetch_analysis,
    fetch_history,
    fixes_applied_count,
    history_count,
    init_db,
    insert_analysis,
    recent_activity_score,
    store_fix_run,
    utc_now,
)
from system_probe import build_system_info, format_uptime, probe_cpu_usage_percent, probe_memory_snapshot

SERVICE_START_MONOTONIC = time.monotonic()
IMAGE_DATA_URL_RE = re.compile(r"^data:(?P<mime>image/[\w.+-]+);base64,(?P<data>.+)$")


def _decode_image_data_url(image_data: str) -> tuple[str, bytes]:
    match = IMAGE_DATA_URL_RE.match(image_data.strip())
    if not match:
        raise HTTPException(status_code=422, detail="image_data must be a base64 image data URL")

    try:
        image_bytes = base64.b64decode(match.group("data"), validate=True)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="image_data is not valid base64 image content") from exc

    if not image_bytes:
        raise HTTPException(status_code=422, detail="image_data must not be empty")

    return match.group("mime"), image_bytes


class ErrorRequest(BaseModel):
    error_message: str
    language: str = ""


class ImageAnalyzeRequest(BaseModel):
    image_data: str
    language: str = ""
    context: str = ""


class AnalysisRecord(BaseModel):
    id: int
    timestamp: str
    error_message: str
    language: str
    severity: str
    explanation: str
    fix: str
    causes: list[str]
    confidence: int
    resources: list[dict[str, str]] = Field(default_factory=list)
    source: str = "text"
    extracted_text: str = ""


class AskRequest(BaseModel):
    question: str
    context: str = ""


class AskResponse(BaseModel):
    answer: str


class HealthResponse(BaseModel):
    status: str
    database: str
    analyses_count: int
    fixes_applied: int
    timestamp: str


class HistoryResponse(BaseModel):
    items: list[AnalysisRecord]


class DashboardSummary(BaseModel):
    total_analyzed: int
    critical_count: int
    fixes_applied: int
    avg_fix_time_seconds: float
    uptime: str


class DashboardMetrics(BaseModel):
    cpu: int
    memory: int
    activity: int


class DashboardResponse(BaseModel):
    summary: DashboardSummary
    metrics: DashboardMetrics
    recent_errors: list[AnalysisRecord]


class FixPlanRequest(BaseModel):
    analysis_id: Optional[int] = None
    error_message: str = ""
    language: str = ""
    severity: str = ""


class FixStep(BaseModel):
    id: int
    label: str
    desc: str
    risk: str
    duration: str


class FixPlanResponse(BaseModel):
    analysis_id: Optional[int] = None
    steps: list[FixStep]


class ApplyFixResponse(BaseModel):
    analysis_id: Optional[int] = None
    status: str
    steps: list[FixStep]
    duration_seconds: float


class AssistantStatusResponse(BaseModel):
    available: bool
    provider: str
    message: str
    model: str


class AssistantActionModel(BaseModel):
    id: str
    label: str
    summary: str
    kind: str
    requires_admin: bool
    risk: str
    params: dict[str, Any] = Field(default_factory=dict)
    score: float = 0.5
    success_count: int = 0
    failure_count: int = 0


class AssistantChatRequest(BaseModel):
    message: str
    context: str = ""


class AssistantChatResponse(BaseModel):
    response: str
    issue_signature: str
    actions: list[AssistantActionModel]
    manual_steps: list[str]
    provider: str
    system_summary: dict[str, Any] | None = None
    auto_run: bool = False


class AssistantRunRequest(BaseModel):
    issue_signature: str
    action_id: str
    approved: bool = False
    as_admin: bool = False
    params: dict[str, Any] = Field(default_factory=dict)


class AssistantRunResponse(BaseModel):
    status: str
    executed: bool
    output: str
    admin_requested: bool
    action: Optional[AssistantActionModel] = None
    issue_signature: str


class AssistantFeedbackRequest(BaseModel):
    issue_signature: str
    action_id: str
    worked: bool
    params: dict[str, Any] = Field(default_factory=dict)


app = FastAPI(
    title="CTRL+YOU API",
    description="Desktop troubleshooting backend for Ctrl + You.",
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:1420",
        "http://127.0.0.1:1420",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "tauri://localhost",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

init_db()
init_assistant_db()


@app.on_event("startup")
def startup() -> None:
    init_db()
    init_assistant_db()


@app.get("/")
def root() -> dict[str, str]:
    return {"status": "CTRL+YOU API is running", "version": "3.0.0"}


@app.get("/health", response_model=HealthResponse)
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "database": "ok",
        "analyses_count": history_count(),
        "fixes_applied": fixes_applied_count(),
        "timestamp": utc_now(),
    }


@app.get("/assistant/status", response_model=AssistantStatusResponse)
def get_assistant_status() -> dict[str, Any]:
    return assistant_status()


@app.post("/assistant/chat", response_model=AssistantChatResponse)
def assistant_chat(request: AssistantChatRequest) -> dict[str, Any]:
    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="message must not be empty")
    return chat_reply(message, request.context)


@app.post("/assistant/run", response_model=AssistantRunResponse)
def assistant_run(request: AssistantRunRequest) -> dict[str, Any]:
    try:
        action = public_action(request.action_id, request.params)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if action is None:
        raise HTTPException(status_code=404, detail="action not found")

    result = execute_action(request.action_id, approved=request.approved, as_admin=request.as_admin, params=request.params)
    record_action_run(
        request.issue_signature,
        action,
        result["status"],
        result["output"],
        request.as_admin or action["requires_admin"],
    )
    return {
        "status": result["status"],
        "executed": result["executed"],
        "output": result["output"],
        "admin_requested": result["admin_requested"],
        "action": action,
        "issue_signature": request.issue_signature,
    }


@app.post("/assistant/feedback")
def assistant_feedback(request: AssistantFeedbackRequest) -> dict[str, bool]:
    try:
        action = public_action(request.action_id, request.params)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if action is None:
        raise HTTPException(status_code=404, detail="action not found")
    feedback_action(request.issue_signature, action, request.worked)
    return {"stored": True}


@app.get("/history", response_model=HistoryResponse)
def list_history(
    limit: int = Query(default=100, ge=1, le=500),
    severity: str = Query(default=""),
    search: str = Query(default=""),
) -> dict[str, Any]:
    return {"items": fetch_history(limit=limit, severity=severity, search=search)}


@app.delete("/history")
def delete_history() -> dict[str, bool]:
    clear_history()
    return {"cleared": True}


@app.delete("/history/{analysis_id}")
def delete_history_item(analysis_id: int) -> dict[str, bool]:
    deleted = delete_analysis(analysis_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="analysis not found")
    return {"deleted": True}


@app.post("/analyze-error", response_model=AnalysisRecord)
def analyze_error(request: ErrorRequest) -> dict[str, Any]:
    analysis = analyze_error_text(request.error_message, request.language)
    record = insert_analysis(request.error_message, analysis)
    record["source"] = "text"
    record["extracted_text"] = ""
    return record


@app.post("/analyze-image", response_model=AnalysisRecord)
def analyze_image(request: ImageAnalyzeRequest) -> dict[str, Any]:
    mime_type, image_bytes = _decode_image_data_url(request.image_data)
    try:
        extracted_text = extract_error_text_from_image(image_bytes, mime_type, request.context)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    combined_text = extracted_text if not request.context.strip() else f"{extracted_text}\n\nContext note: {request.context.strip()}"
    analysis = analyze_error_text(combined_text, request.language)
    record = insert_analysis(combined_text, analysis)
    record["source"] = "image"
    record["extracted_text"] = extracted_text
    return record


@app.get("/dashboard", response_model=DashboardResponse)
def dashboard() -> dict[str, Any]:
    memory_snapshot = probe_memory_snapshot()
    return {
        "summary": {
            "total_analyzed": history_count(),
            "critical_count": critical_count(),
            "fixes_applied": fixes_applied_count(),
            "avg_fix_time_seconds": average_fix_time(),
            "uptime": format_uptime(time.monotonic() - SERVICE_START_MONOTONIC),
        },
        "metrics": {
            "cpu": probe_cpu_usage_percent(),
            "memory": memory_snapshot["percent"],
            "activity": recent_activity_score(),
        },
        "recent_errors": fetch_history(limit=4),
    }


@app.post("/ask", response_model=AskResponse)
def ask_assistant(request: AskRequest) -> dict[str, str]:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="question must not be empty")

    answer = chat_reply(question, request.context)["response"]
    return {"answer": answer}


@app.get("/system-info")
def system_info() -> dict[str, Any]:
    return build_system_info(SERVICE_START_MONOTONIC)


@app.post("/fix-plan", response_model=FixPlanResponse)
def fix_plan(request: FixPlanRequest) -> dict[str, Any]:
    analysis = resolve_fix_context(request.analysis_id, request.error_message, request.language, request.severity)
    steps, _ = build_fix_steps(analysis)
    return {"analysis_id": analysis.get("id"), "steps": steps}


@app.post("/apply-fix", response_model=ApplyFixResponse)
def apply_fix(request: FixPlanRequest) -> dict[str, Any]:
    analysis = resolve_fix_context(request.analysis_id, request.error_message, request.language, request.severity)
    steps, duration_seconds = build_fix_steps(analysis)
    store_fix_run(analysis.get("id"), steps, duration_seconds)
    return {
        "analysis_id": analysis.get("id"),
        "status": "applied",
        "steps": steps,
        "duration_seconds": duration_seconds,
    }


@app.get("/history/{analysis_id}", response_model=AnalysisRecord)
def get_history_item(analysis_id: int) -> dict[str, Any]:
    analysis = fetch_analysis(analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    return analysis
