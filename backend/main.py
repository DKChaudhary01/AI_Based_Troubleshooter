from __future__ import annotations

import base64
import os
import re
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from actions import execute_action, list_runtime_versions, public_action
from assistant import (
    assistant_status,
    capture_response_feedback_improvement,
    chat_reply,
    extract_error_text_from_image,
    synthesize_speech,
    transcribe_audio,
)
from assistant_automation import ensure_scheduler_running
from assistant_store import feedback_action, feedback_response, init_assistant_db, record_action_run
from download_automation import (
    close_remote_browser_session,
    load_download_policy,
    open_remote_download_browser,
    resolve_executable_from_hints,
    run_instant_dll_autofix,
    run_local_dll_repair,
    run_remote_dll_repair,
    save_download_policy,
)
from fixes import build_fix_steps, resolve_fix_context
from optimizer import run_optimizer_tasks, scan_optimizer_overview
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
from system_probe import (
    build_cpu_info,
    build_memory_info,
    build_os_info,
    collect_environment_rows,
    load_package_versions,
    probe_runtime_versions,
)

SERVICE_START_MONOTONIC = time.monotonic()
IMAGE_DATA_URL_RE = re.compile(r"^data:(?P<mime>image/[\w.+-]+);base64,(?P<data>.+)$")
AUDIO_DATA_URL_RE = re.compile(r"^data:(?P<mime>audio/[\w.+-]+);base64,(?P<data>.+)$")
AUTOSTART_BATCH_NAME = "CTRL+YOU Launch.bat"


def _enrich_runtime_item(runtime: dict[str, Any]) -> dict[str, Any]:
    enriched = dict(runtime)
    install_key = str(enriched.get("install_key") or "").strip()
    if str(enriched.get("status") or "").lower() == "missing" and install_key:
        enriched["install_action"] = public_action("runtime.install_package", {"runtime": install_key})
        enriched["update_action"] = None
    elif install_key:
        enriched["install_action"] = None
        enriched["update_action"] = public_action("runtime.install_package", {"runtime": install_key})
    else:
        enriched["install_action"] = None
        enriched["update_action"] = None
    return enriched


def _enrich_runtime_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [_enrich_runtime_item(item) for item in items]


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


def _decode_audio_data_url(audio_data: str) -> tuple[str, bytes]:
    match = AUDIO_DATA_URL_RE.match(audio_data.strip())
    if not match:
        raise HTTPException(status_code=422, detail="audio_data must be a base64 audio data URL")

    try:
        audio_bytes = base64.b64decode(match.group("data"), validate=True)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="audio_data is not valid base64 audio content") from exc

    if not audio_bytes:
        raise HTTPException(status_code=422, detail="audio_data must not be empty")

    return match.group("mime"), audio_bytes


def _startup_directory() -> Path:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise HTTPException(status_code=500, detail="APPDATA is not available on this system")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _autostart_batch_path() -> Path:
    return _startup_directory() / AUTOSTART_BATCH_NAME


def _candidate_launch_targets() -> list[Path]:
    home = Path.home()
    project_root = Path(__file__).resolve().parents[1]
    return [
        home / "OneDrive" / "Desktop" / "CTRL+YOU Relaunch Stack.bat",
        home / "Desktop" / "CTRL+YOU Relaunch Stack.bat",
        project_root / "scripts" / "relaunch-stack.ps1",
        Path(r"D:\Softwares\ctrl+you\src-tauri\target\debug\CTRL+YOU.exe"),
        Path(r"D:\Softwares\ctrl+you\src-tauri\target\release\CTRL+YOU.exe"),
        project_root / "src-tauri" / "target" / "debug" / "CTRL+YOU.exe",
        project_root / "src-tauri" / "target" / "release" / "CTRL+YOU.exe",
    ]


def _resolve_launch_target() -> Path | None:
    for candidate in _candidate_launch_targets():
        if candidate.exists():
            return candidate
    return None


def _autostart_enabled() -> bool:
    return _autostart_batch_path().exists()


def _write_autostart_batch() -> str:
    target = _resolve_launch_target()
    if target is None:
        raise HTTPException(status_code=500, detail="No launch target was found for CTRL+YOU")

    startup_dir = _startup_directory()
    startup_dir.mkdir(parents=True, exist_ok=True)
    quoted_target = str(target).replace('"', '""')

    if target.suffix.lower() == ".ps1":
        contents = (
            "@echo off\r\n"
            f"powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File \"{quoted_target}\"\r\n"
        )
    else:
        contents = (
            "@echo off\r\n"
            f"start \"\" \"{quoted_target}\"\r\n"
        )

    _autostart_batch_path().write_text(contents, encoding="utf-8")
    return str(target)


def _remove_autostart_batch() -> None:
    batch_path = _autostart_batch_path()
    if batch_path.exists():
        batch_path.unlink()


class ErrorRequest(BaseModel):
    error_message: str
    language: str = ""


class ImageAnalyzeRequest(BaseModel):
    image_data: str
    language: str = ""
    context: str = ""


class AssistantVisionRequest(BaseModel):
    image_data: str
    language: str = ""
    context: str = ""
    provider: str = "auto"


class AssistantVisionResponse(BaseModel):
    extracted_text: str
    error_message: str
    severity: str
    fix: str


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
    kind: str = "info"
    action_id: Optional[str] = None
    params: dict[str, Any] = Field(default_factory=dict)
    action: dict[str, Any] | None = None
    auto_run: bool = False
    status: str = "pending"
    output: str = ""


class FixPlanResponse(BaseModel):
    analysis_id: Optional[int] = None
    issue_signature: str
    steps: list[FixStep]


class ApplyFixResponse(BaseModel):
    analysis_id: Optional[int] = None
    issue_signature: str
    status: str
    steps: list[FixStep]
    duration_seconds: float
    executed_steps: int = 0
    pending_steps: int = 0


class AssistantStatusResponse(BaseModel):
    available: bool
    provider: str
    message: str
    model: str
    preferred_provider: str = "auto"
    providers: dict[str, dict[str, Any]] = Field(default_factory=dict)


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
    prefer_gemini: bool = False
    provider: str = "auto"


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


class AssistantResponseFeedbackRequest(BaseModel):
    issue_signature: str
    issue_text: str
    response_text: str
    worked: bool
    action_keys: list[str] = Field(default_factory=list)


class AssistantTranscribeRequest(BaseModel):
    audio_data: str
    provider: str = "auto"


class AssistantTranscribeResponse(BaseModel):
    transcript: str
    provider: str
    model: str


class AssistantSpeechRequest(BaseModel):
    text: str
    provider: str = "auto"
    voice_profile: str = "neutral"


class AssistantSpeechResponse(BaseModel):
    audio_data: str
    provider: str
    model: str


class AutoStartRequest(BaseModel):
    enabled: bool


class AutoStartResponse(BaseModel):
    enabled: bool
    target: str = ""


class DownloadAutomationPolicyModel(BaseModel):
    allow_remote_downloads: bool = False
    trusted_domains: list[str] = Field(default_factory=list)
    max_version_attempts: int = 5
    scan_with_defender: bool = True
    check_virustotal: bool = False
    virustotal_api_key: str = ""


class ExecutableResolveRequest(BaseModel):
    process_name: str = ""
    window_title: str = ""
    note: str = ""


class ExecutableResolveResponse(BaseModel):
    path: str = ""
    source: str = ""
    candidate: str = ""


class LocalDllRepairRequest(BaseModel):
    exe_path: str
    issue_text: str = ""
    issue_explanation: str = ""
    dll_name: str = ""
    candidate_paths: list[str] = Field(default_factory=list)
    max_attempts: int | None = None


class RemoteDllRepairRequest(BaseModel):
    exe_path: str
    issue_text: str = ""
    issue_explanation: str = ""
    dll_name: str = ""
    source_urls: list[str] = Field(default_factory=list)
    max_attempts: int | None = None


class RemoteBrowserLaunchRequest(BaseModel):
    source_url: str
    issue_text: str = ""
    issue_explanation: str = ""
    dll_name: str = ""


class OptimizerOverviewResponse(BaseModel):
    scanned_at: str
    drives: list[dict[str, Any]]
    junk: dict[str, Any]
    idle_processes: list[dict[str, Any]]
    stale_registry_entries: list[dict[str, Any]]
    recommendations: list[str] = Field(default_factory=list)


class OptimizerRunRequest(BaseModel):
    run_junk_cleanup: bool = False
    process_ids: list[int] = Field(default_factory=list)
    registry_entry_ids: list[str] = Field(default_factory=list)


class OptimizerRunResult(BaseModel):
    id: str
    label: str
    status: str
    output: str
    reclaimed_bytes: int | None = None
    closed_count: int | None = None
    removed_count: int | None = None
    backup_dir: str | None = None
    admin_requested: bool = False


class OptimizerRunResponse(BaseModel):
    ran_at: str
    results: list[OptimizerRunResult]
    overview: OptimizerOverviewResponse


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
        "https://tauri.localhost",
        "http://tauri.localhost",
        "app://localhost",
        "asset://localhost",
        "null",
    ],
    allow_origin_regex=r"^(?:tauri|app|asset|https?)://(?:localhost|127\.0\.0\.1)(?::\d+)?$",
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
    ensure_scheduler_running()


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


@app.get("/app/autostart", response_model=AutoStartResponse)
def get_app_autostart() -> dict[str, Any]:
    target = _resolve_launch_target()
    return {
        "enabled": _autostart_enabled(),
        "target": str(target) if target else "",
    }


@app.post("/app/autostart", response_model=AutoStartResponse)
def set_app_autostart(request: AutoStartRequest) -> dict[str, Any]:
    if request.enabled:
        target = _write_autostart_batch()
        return {"enabled": True, "target": target}

    _remove_autostart_batch()
    return {"enabled": False, "target": ""}


@app.get("/download-automation/policy", response_model=DownloadAutomationPolicyModel)
def get_download_automation_policy() -> dict[str, Any]:
    return load_download_policy()


@app.post("/app/resolve-executable", response_model=ExecutableResolveResponse)
def resolve_executable(request: ExecutableResolveRequest) -> dict[str, Any]:
    try:
        return resolve_executable_from_hints(
            process_name=request.process_name,
            window_title=request.window_title,
            note=request.note,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/download-automation/policy", response_model=DownloadAutomationPolicyModel)
def set_download_automation_policy(request: DownloadAutomationPolicyModel) -> dict[str, Any]:
    return save_download_policy(request.model_dump())


@app.get("/assistant/status", response_model=AssistantStatusResponse)
def get_assistant_status(provider: str = Query(default="auto")) -> dict[str, Any]:
    return assistant_status(provider)


@app.post("/assistant/chat", response_model=AssistantChatResponse)
def assistant_chat(request: AssistantChatRequest) -> dict[str, Any]:
    message = request.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="message must not be empty")
    return chat_reply(
        message,
        request.context,
        prefer_gemini=request.prefer_gemini,
        provider_preference=request.provider,
    )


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


@app.post("/assistant/response-feedback")
def assistant_response_feedback(request: AssistantResponseFeedbackRequest) -> dict[str, Any]:
    feedback_response(
        request.issue_signature,
        request.issue_text,
        request.response_text,
        request.action_keys,
        request.worked,
    )
    improvement = None
    if not request.worked:
        try:
            improvement = capture_response_feedback_improvement(
                request.issue_signature,
                request.issue_text,
                request.response_text,
                request.action_keys,
                "auto",
            )
        except Exception:
            improvement = None
    return {"stored": True, "improvement": improvement}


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
    return insert_analysis(request.error_message, analysis, source="text", extracted_text="")


@app.post("/analyze-image", response_model=AnalysisRecord)
def analyze_image(request: ImageAnalyzeRequest) -> dict[str, Any]:
    mime_type, image_bytes = _decode_image_data_url(request.image_data)
    try:
        extracted_text = extract_error_text_from_image(image_bytes, mime_type, request.context)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    combined_text = extracted_text if not request.context.strip() else f"{extracted_text}\n\nContext note: {request.context.strip()}"
    analysis = analyze_error_text(combined_text, request.language)
    return insert_analysis(combined_text, analysis, source="image", extracted_text=extracted_text)


@app.post("/assistant/vision-context", response_model=AssistantVisionResponse)
def assistant_vision_context(request: AssistantVisionRequest) -> dict[str, Any]:
    mime_type, image_bytes = _decode_image_data_url(request.image_data)
    try:
        extracted_text = extract_error_text_from_image(image_bytes, mime_type, request.context, request.provider)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    combined_text = extracted_text if not request.context.strip() else f"{extracted_text}\n\nContext note: {request.context.strip()}"
    analysis = analyze_error_text(combined_text, request.language)
    return {
        "extracted_text": extracted_text,
        "error_message": analysis.get("error_message", extracted_text),
        "severity": analysis.get("severity", "info"),
        "fix": analysis.get("fix", ""),
    }


@app.post("/assistant/transcribe", response_model=AssistantTranscribeResponse)
def assistant_transcribe(request: AssistantTranscribeRequest) -> dict[str, Any]:
    mime_type, audio_bytes = _decode_audio_data_url(request.audio_data)
    try:
        return transcribe_audio(audio_bytes, mime_type, request.provider)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/assistant/speak", response_model=AssistantSpeechResponse)
def assistant_speak(request: AssistantSpeechRequest) -> dict[str, Any]:
    text = request.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="text must not be empty")
    try:
        return synthesize_speech(text, request.provider, request.voice_profile)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/optimizer/overview", response_model=OptimizerOverviewResponse)
def optimizer_overview() -> dict[str, Any]:
    return scan_optimizer_overview()


@app.post("/optimizer/run", response_model=OptimizerRunResponse)
def optimizer_run(request: OptimizerRunRequest) -> dict[str, Any]:
    return run_optimizer_tasks(
        run_junk_cleanup=request.run_junk_cleanup,
        process_ids=request.process_ids,
        registry_entry_ids=request.registry_entry_ids,
    )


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
    payload = build_system_info(SERVICE_START_MONOTONIC)
    payload["runtime"] = _enrich_runtime_items(payload.get("runtime", []))
    return payload


@app.get("/system-info/os")
def system_info_os() -> dict[str, Any]:
    return build_os_info(SERVICE_START_MONOTONIC)


@app.get("/system-info/cpu")
def system_info_cpu() -> dict[str, Any]:
    return build_cpu_info()


@app.get("/system-info/memory")
def system_info_memory() -> dict[str, Any]:
    return build_memory_info()


@app.get("/system-info/env")
def system_info_env() -> dict[str, Any]:
    return {"items": collect_environment_rows()}


@app.get("/system-info/runtime")
def system_info_runtime() -> dict[str, Any]:
    return {"items": _enrich_runtime_items(probe_runtime_versions())}


@app.get("/system-info/runtime-options/{runtime_key}")
def system_info_runtime_options(
    runtime_key: str,
    current_version: str = Query(default=""),
    family: str = Query(default=""),
) -> dict[str, Any]:
    try:
        return list_runtime_versions(
            runtime_key.strip().lower(),
            current_version=current_version,
            family=family,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/system-info/npm-packages")
def system_info_packages() -> dict[str, Any]:
    return {"items": load_package_versions()}


@app.post("/fix-plan", response_model=FixPlanResponse)
def fix_plan(request: FixPlanRequest) -> dict[str, Any]:
    analysis = resolve_fix_context(request.analysis_id, request.error_message, request.language, request.severity)
    issue_signature, steps, _ = build_fix_steps(analysis)
    return {"analysis_id": analysis.get("id"), "issue_signature": issue_signature, "steps": steps}


@app.post("/apply-fix", response_model=ApplyFixResponse)
def apply_fix(request: FixPlanRequest) -> dict[str, Any]:
    analysis = resolve_fix_context(request.analysis_id, request.error_message, request.language, request.severity)
    issue_signature, steps, _ = build_fix_steps(analysis)
    started_at = time.monotonic()
    executed_steps = 0
    pending_steps = 0
    completed_steps: list[dict[str, Any]] = []

    for step in steps:
        current_step = dict(step)
        action_id = current_step.get("action_id")
        params = current_step.get("params") or {}

        if action_id and current_step.get("auto_run"):
            result = execute_action(action_id, approved=True, as_admin=False, params=params)
            action = public_action(action_id, params)
            if action is not None:
                record_action_run(
                    issue_signature,
                    action,
                    result["status"],
                    result["output"],
                    False,
                )
            current_step["status"] = result["status"]
            current_step["output"] = result["output"]
            current_step["action"] = action
            if result.get("executed"):
                executed_steps += 1
        elif action_id:
            current_step["status"] = "awaiting_approval"
            current_step["output"] = "This step is ready to run from Guided Fix after your click."
            pending_steps += 1
        else:
            current_step["status"] = current_step.get("status") or "pending"

        completed_steps.append(current_step)

    duration_seconds = round(time.monotonic() - started_at, 2)
    store_fix_run(analysis.get("id"), completed_steps, duration_seconds)

    final_status = "completed"
    if pending_steps:
        final_status = "awaiting_approval"
    if any(step.get("status") == "failed" for step in completed_steps):
        final_status = "partial"

    return {
        "analysis_id": analysis.get("id"),
        "issue_signature": issue_signature,
        "status": final_status,
        "steps": completed_steps,
        "duration_seconds": duration_seconds,
        "executed_steps": executed_steps,
        "pending_steps": pending_steps,
    }


@app.post("/guided-fix/local-dll-repair")
def guided_fix_local_dll_repair(request: LocalDllRepairRequest) -> dict[str, Any]:
    try:
        return run_local_dll_repair(
            exe_path=request.exe_path,
            issue_text=request.issue_text,
            issue_explanation=request.issue_explanation,
            dll_name=request.dll_name,
            candidate_paths=request.candidate_paths,
            max_attempts=request.max_attempts,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/guided-fix/remote-dll-repair")
def guided_fix_remote_dll_repair(request: RemoteDllRepairRequest) -> dict[str, Any]:
    try:
        return run_remote_dll_repair(
            exe_path=request.exe_path,
            issue_text=request.issue_text,
            issue_explanation=request.issue_explanation,
            dll_name=request.dll_name,
            source_urls=request.source_urls,
            max_attempts=request.max_attempts,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/guided-fix/instant-dll-autofix")
def guided_fix_instant_dll_autofix(request: RemoteDllRepairRequest) -> dict[str, Any]:
    try:
        return run_instant_dll_autofix(
            exe_path=request.exe_path,
            issue_text=request.issue_text,
            issue_explanation=request.issue_explanation,
            dll_name=request.dll_name,
            source_urls=request.source_urls,
            max_attempts=request.max_attempts,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/guided-fix/open-remote-browser")
def guided_fix_open_remote_browser(request: RemoteBrowserLaunchRequest) -> dict[str, Any]:
    try:
        return open_remote_download_browser(
            source_url=request.source_url,
            issue_text=request.issue_text,
            issue_explanation=request.issue_explanation,
            dll_name=request.dll_name,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.delete("/guided-fix/open-remote-browser/{session_id}")
def guided_fix_close_remote_browser(session_id: str) -> dict[str, Any]:
    try:
        return close_remote_browser_session(session_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/history/{analysis_id}", response_model=AnalysisRecord)
def get_history_item(analysis_id: int) -> dict[str, Any]:
    analysis = fetch_analysis(analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="analysis not found")
    return analysis
