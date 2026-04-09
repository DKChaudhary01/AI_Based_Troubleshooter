import json
import os
from pathlib import Path

try:
    from google import genai
    from google.genai import errors as genai_errors
except Exception:
    genai = None
    genai_errors = None

MODEL = "gemini-2.5-flash"


def _load_local_key():
    config_paths = [
        Path(__file__).resolve().parent / "config.local.json",
        Path(__file__).resolve().parent / "config.json",
    ]
    for path in config_paths:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            continue
        key = str(data.get("GEMINI_API_KEY", "")).strip()
        if key:
            return key, path.name
    return "", ""


def _get_client():
    if genai is None:
        return None, "google-genai is not installed. Run: python -m pip install google-genai"

    source = "environment"
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        key, source = _load_local_key()
    if not key:
        return None, "GEMINI_API_KEY is not set. Add it to the environment or config.local.json."
    if not key.startswith("AIza") and len(key) < 20:
        return None, f"Gemini API key format looks invalid from {source}."

    try:
        return genai.Client(api_key=key), source
    except Exception as ex:
        return None, f"Failed to initialize Gemini client: {ex}"


def _request_text(prompt: str):
    client, source = _get_client()
    if not client:
        return "", source

    try:
        response = client.models.generate_content(model=MODEL, contents=prompt)
        return (response.text or "").strip(), ""
    except Exception as ex:
        if genai_errors is not None and isinstance(ex, genai_errors.ClientError):
            return "", f"Gemini client error: {ex}"
        return "", f"Gemini request failed: {ex}"


def _extract_json(text: str):
    cleaned = text.strip()
    if cleaned.startswith("```"):
        parts = cleaned.split("```")
        for part in parts:
            part = part.strip()
            if part.startswith("json"):
                return part[4:].strip()
            if part.startswith("{"):
                return part
    return cleaned


def get_api_status():
    client, source = _get_client()
    if not client:
        return False, source
    return True, f"Gemini API key loaded from {source}."


def _lines(text: str):
    result = []
    for line in text.splitlines():
        line = line.strip(" -\t")
        if not line:
            continue
        if ". " in line[:4]:
            line = line.split(". ", 1)[1]
        result.append(line)
    return result


def get_chatgpt_solutions_with_status(query: str, signature: str, diagnostics: dict, known: list[str]):
    prompt = (
        "Return strict JSON only. No markdown.\n"
        "Schema: {\"solutions\":[{\"label\":string,\"kind\":\"cmd\"|\"powershell\"|\"manual\",\"command\":string,\"requires_admin\":boolean,\"reason\":string}]}\n"
        "Prefer executable Windows actions when possible. For install/open requests, return cmd or powershell actions that open official installer pages, start downloads, or launch apps.\n"
        "Only use kind=manual when there is truly no executable action available.\n"
        f"Issue: {query}\n"
        f"Signature: {signature}\n"
        f"Health: CPU {diagnostics.get('cpu')} RAM {diagnostics.get('ram')} Disk {diagnostics.get('disk')}\n"
        f"Known local solutions: {known}"
    )

    text, err = _request_text(prompt)
    if err:
        return [], err

    try:
        data = json.loads(_extract_json(text))
        solutions = data.get("solutions", [])
        if not isinstance(solutions, list):
            return [], "Gemini returned invalid solutions format."
        return solutions[:5], ""
    except json.JSONDecodeError:
        return [], "Gemini did not return valid JSON for solutions."


def chat_with_agent(query: str, context: dict):
    prompt = (
        "You are SmartFix, a Windows desktop assistant.\n"
        "Return strict JSON only. No markdown, no code fences.\n"
        "Schema: {\"response\":string,\"actions\":[{\"label\":string,\"kind\":\"cmd\"|\"powershell\"|\"manual\",\"command\":string,\"requires_admin\":boolean,\"reason\":string}]}\n"
        "Prefer executable actions. For install, download, open, launch, media, and system-fix requests, return cmd or powershell commands whenever Windows can do something directly.\n"
        "Use kind=manual only when you cannot provide any executable action at all.\n"
        f"User query: {query}\n"
        f"Context: {json.dumps(context, ensure_ascii=True)}"
    )

    text, err = _request_text(prompt)
    if err:
        return {"ok": False, "response": "", "actions": [], "error": err}

    try:
        data = json.loads(_extract_json(text))
        response = str(data.get("response", "")).strip()
        actions = data.get("actions", [])
        if not isinstance(actions, list):
            actions = []
        normalized = []
        for action in actions:
            if isinstance(action, dict):
                normalized.append(
                    {
                        "label": str(action.get("label", "")).strip(),
                        "kind": str(action.get("kind", "manual")).strip(),
                        "command": action.get("command", ""),
                        "requires_admin": bool(action.get("requires_admin", False)),
                        "reason": str(action.get("reason", "")).strip(),
                    }
                )
        return {"ok": True, "response": response, "actions": normalized, "error": ""}
    except json.JSONDecodeError:
        return {"ok": True, "response": text.strip(), "actions": [], "error": ""}
