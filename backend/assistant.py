from __future__ import annotations

import base64
import difflib
import hashlib
import html
import io
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from actions import (
    catalog_for_prompt,
    command_preview,
    get_install_tool_details,
    normalize_custom_tool_name,
    normalize_install_tool_name,
    normalize_known_app_name,
    normalize_media_platform,
    normalize_media_transport,
    public_action,
    resolve_custom_tool_request,
)
from assistant_store import response_feedback_context, seed_action, top_actions
from custom_tools import get_custom_tool
from issue_profiles import ISSUE_PROFILES, detect_issue_signature, get_issue_profile
from rules import analyze_error_text
from runtime_paths import config_search_dirs, runtime_data_dir
from self_improvement import list_self_improvements, save_self_improvement
from system_probe import build_system_info

try:
    from google import genai
    from google.genai import errors as genai_errors
    from google.genai import types as genai_types
except Exception:
    genai = None
    genai_errors = None
    genai_types = None

try:
    from openai import OpenAI
except Exception:
    OpenAI = None


def _env_float(name: str, default: float) -> float:
    raw = str(os.getenv(name, "")).strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default

GEMINI_MODEL = os.getenv("CTRL_YOU_GEMINI_MODEL", "gemini-2.5-flash")
OPENAI_MODEL = os.getenv("CTRL_YOU_OPENAI_MODEL", "gpt-4o-mini")
OPENAI_TRANSCRIBE_MODEL = os.getenv("CTRL_YOU_OPENAI_TRANSCRIBE_MODEL", "gpt-4o-mini-transcribe")
OPENAI_TRANSCRIBE_LANGUAGE = os.getenv("CTRL_YOU_OPENAI_TRANSCRIBE_LANGUAGE", "en").strip() or "en"
OPENAI_TTS_MODEL = os.getenv("CTRL_YOU_OPENAI_TTS_MODEL", "gpt-4o-mini-tts")
OPENAI_TTS_VOICE = os.getenv("CTRL_YOU_OPENAI_TTS_VOICE", "alloy")
OPENAI_TTS_VOICE_BY_PROFILE = {
    "neutral": OPENAI_TTS_VOICE,
    "polished_assistant": OPENAI_TTS_VOICE,
    "sol_inspired": "marin",
    "japanese_bright": "shimmer",
    "tokyo_student": "shimmer",
    "anime_companion": "nova",
    "cozy_streamer": "nova",
    "soft_english": "shimmer",
    "british_lady": "alloy",
    "warm_storyteller": "fable",
    "cinematic_heroine": "sage",
    "space_captain": "echo",
    "crisp_operator": "ash",
    "friendly_student": "ash",
    "calm_mentor": "echo",
    "radio_host": "ballad",
    "deep_presenter": "onyx",
    "noir_detective": "onyx",
    "fantasy_guardian": "sage",
    "mecha_pilot": "coral",
}
OPENAI_TTS_INSTRUCTIONS_BY_PROFILE = {
    "sol_inspired": "Speak in a savvy, relaxed, warm, and natural tone. Sound composed, unhurried, and quietly confident.",
}
SUPPORTED_TTS_ENGINES = {
    "auto",
    "openai",
    "aivis",
    "chatterbox",
    "xtts",
    "melo",
    "orca",
    "azure_container",
    "browser",
}
DEFAULT_TTS_ENGINE = os.getenv("CTRL_YOU_TTS_ENGINE_DEFAULT", "auto")
AIVIS_BASE_URL = os.getenv("CTRL_YOU_AIVIS_BASE_URL", "http://127.0.0.1:10101").rstrip("/")
AIVIS_TIMEOUT_SECONDS = _env_float("CTRL_YOU_AIVIS_TIMEOUT_SECONDS", 6.5)
EXTERNAL_TTS_TIMEOUT_SECONDS = _env_float("CTRL_YOU_EXTERNAL_TTS_TIMEOUT_SECONDS", 8.0)
TTS_ENGINE_LABELS = {
    "auto": "Auto voice routing",
    "openai": "OpenAI TTS",
    "aivis": "AivisSpeech",
    "chatterbox": "Chatterbox Multilingual",
    "xtts": "XTTS-v2",
    "melo": "MeloTTS",
    "orca": "Picovoice Orca",
    "azure_container": "Azure speech container",
    "browser": "Windows/browser voice",
}
CONFIG_NAMES = ("config.local.json", "config.json")
SYSTEM_SNAPSHOT_TTL_SECONDS = 8.0
AUTO_RUN_KINDS = {"local", "cmd", "uri", "url", "powershell", "media"}
AUTO_RUN_RISKS = {"none", "low"}
SUPPORTED_PROVIDER_PREFERENCES = {"auto", "openai", "gemini", "local", "online_db"}
REMOTE_PROVIDER_ORDER = ("gemini", "openai")
ONLINE_DB_TIMEOUT_SECONDS = 5.0
RUNTIME_ERROR_TTL_SECONDS = 300.0
PROVIDER_VALIDATION_TTL_SECONDS = 300.0
VOICE_ENGINE_VALIDATION_TTL_SECONDS = 20.0
_SYSTEM_SNAPSHOT_CACHE: dict[str, Any] | None = None
_SYSTEM_SNAPSHOT_CACHE_AT = 0.0
_RUNTIME_ERRORS: dict[str, dict[str, Any]] = {
    "gemini": {"message": None, "at": 0.0},
    "openai": {"message": None, "at": 0.0},
}
_PROVIDER_VALIDATION: dict[str, dict[str, Any]] = {
    "openai": {"available": None, "message": "", "at": 0.0},
    "gemini": {"available": None, "message": "", "at": 0.0},
}
_VOICE_ENGINE_VALIDATION: dict[str, dict[str, Any]] = {
    "aivis": {"available": None, "message": "", "at": 0.0},
}

WINDOWS_OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Foundation.IAsyncOperation`1, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.RandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$null = [WindowsRuntimeSystemExtensions]
$null = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages

$awaiter = [WindowsRuntimeSystemExtensions].GetMember('GetAwaiter', 'Method', 'Public,Static') |
  Where-Object { $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } |
  Select-Object -First 1

function Invoke-Async([object]$AsyncTask, [Type]$As) {
  return $awaiter.MakeGenericMethod($As).Invoke($null, @($AsyncTask)).GetResult()
}

$path = $env:CTRL_YOU_OCR_IMAGE_PATH
if ([string]::IsNullOrWhiteSpace($path) -or -not (Test-Path -LiteralPath $path)) {
  throw 'Image file not found for OCR.'
}

$fileOp = [Windows.Storage.StorageFile]::GetFileFromPathAsync($path)
$storageFile = Invoke-Async $fileOp -As ([Windows.Storage.StorageFile])
$contentOp = $storageFile.OpenAsync([Windows.Storage.FileAccessMode]::Read)
$fileStream = Invoke-Async $contentOp -As ([Windows.Storage.Streams.IRandomAccessStream])
$decoderOp = [Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($fileStream)
$bitmapDecoder = Invoke-Async $decoderOp -As ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmapOp = $bitmapDecoder.GetSoftwareBitmapAsync()
$softwareBitmap = Invoke-Async $bitmapOp -As ([Windows.Graphics.Imaging.SoftwareBitmap])

$ocrEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $ocrEngine) {
  $ocrEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language 'en-US'))
}
if ($null -eq $ocrEngine) {
  throw 'Windows OCR is not available on this system.'
}

$ocrOp = $ocrEngine.RecognizeAsync($softwareBitmap)
$ocrResult = Invoke-Async $ocrOp -As ([Windows.Media.Ocr.OcrResult])
$text = ($ocrResult.Lines | ForEach-Object { $_.Text }) -join [Environment]::NewLine
$text.Trim()
"""

ASSISTANT_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "response": {"type": "string"},
        "issue_signature": {"type": "string"},
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string"},
                    "params": {"type": "object"},
                },
                "required": ["id", "params"],
            },
        },
        "manual_steps": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
    "required": ["response", "issue_signature", "actions", "manual_steps"],
}

VOLUME_PATTERN = re.compile(
    r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:set|change|make|keep|turn|adjust)?\s*"
    r"(?:the\s*)?(?:volume|sound)(?:\s+level)?\s*(?:to|at)?\s*(\d{1,3})\s*(?:%|percent)?\s*$",
    re.IGNORECASE,
)
BRIGHTNESS_PATTERN = re.compile(
    r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:set|change|make|keep|turn|adjust)?\s*"
    r"(?:the\s*)?(?:brightness|screen brightness|display brightness)\s*(?:to|at)?\s*(\d{1,3})\s*(?:%|percent)?\s*$",
    re.IGNORECASE,
)
OPEN_REQUEST_PATTERN = re.compile(
    r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:open|oepn|opne|launch|start)\s+(?P<target>.+?)\s*$",
    re.IGNORECASE,
)
TOGGLE_REQUEST_PATTERNS = (
    re.compile(
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:turn|switch|set)\s+(?P<state>on|off)\s+(?:the\s+)?(?P<target>.+?)\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:turn|switch|set)\s+(?:the\s+)?(?P<target>.+?)\s+(?P<state>on|off)\s*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?P<verb>enable|disable)\s+(?:the\s+)?(?P<target>.+?)\s*$",
        re.IGNORECASE,
    ),
)
TOGGLE_TARGET_ALIASES = {
    "bluetooth": "wireless.set_bluetooth",
    "bluethooth": "wireless.set_bluetooth",
    "bluetooth radio": "wireless.set_bluetooth",
    "blue tooth": "wireless.set_bluetooth",
    "bt": "wireless.set_bluetooth",
    "wifi": "network.set_wifi",
    "wi-fi": "network.set_wifi",
    "wi fi": "network.set_wifi",
    "wireless": "network.set_wifi",
    "wireless adapter": "network.set_wifi",
    "wireless network": "network.set_wifi",
}
TOGGLE_TARGET_LABELS = {
    "wireless.set_bluetooth": "Bluetooth",
    "network.set_wifi": "Wi-Fi",
}
CAMERA_PATTERN = re.compile(r"\b(?:camera|webcam)\b", re.IGNORECASE)
MICROPHONE_PATTERN = re.compile(r"\b(?:microphone|mic)\b", re.IGNORECASE)
DRIVER_PATTERN = re.compile(r"\bdriver(?:s)?\b", re.IGNORECASE)
ACCESS_PATTERN = re.compile(r"\b(?:privacy|permission|permissions|access|allow|enable|turn on|unblock)\b", re.IGNORECASE)
GREETING_PATTERN = re.compile(r"^(?:hi|hello|hey|hii+|heyy+|yo|hola|sup|good morning|good evening|good afternoon)\b[!. ]*$", re.IGNORECASE)
FAILURE_PATTERN = re.compile(
    r"\b(?:not\s+working|no\s+working|isn'?t\s+working|stopped\s+working|cannot|can't|cant|won't|unable|blocked|broken|failed|failing|permission denied|denied|not detected|not hearing|can't hear|cannot hear)\b",
    re.IGNORECASE,
)
SELF_APP_PATTERN = re.compile(r"\b(?:ctrl\s*\+?\s*you|your app|this app|assistant app)\b", re.IGNORECASE)
MEDIA_PLAY_PATTERN = re.compile(
    r"\b(?:play|paly|plya|watch|listen to|listen|open)\s+(?P<query>.+?)\s+(?:on|in|using)\s+(?P<platform>[a-z0-9+ ._-]+)\s*$",
    re.IGNORECASE,
)
STORAGE_PRESSURE_PATTERN = re.compile(
    r"\b(?:out of space|running out of space|low disk space|disk full|storage full|storage almost full|not enough space|c drive full|c drive is full|local disk c|system drive full)\b",
    re.IGNORECASE,
)
FOLLOW_UP_CONTEXT_PATTERN = re.compile(
    r"^\s*(?:and|also|again|same|same issue|same problem|that|this|it|what about|how about|previous|earlier|the same)\b",
    re.IGNORECASE,
)
EXACT_COMMAND_PATTERN = re.compile(
    r"\b(?:exact|manual|just|show|give|share|copy)\s+(?:the\s+)?(?:powershell|cmd|command prompt|winget|choco|chocolatey|script|command)\b|\b(?:powershell|cmd|winget|choco|chocolatey)\s+command\b",
    re.IGNORECASE,
)
ACKNOWLEDGEMENT_PATTERN = re.compile(
    r"^\s*(?:(?:ok(?:ay)?|sure|fine|got it|understood|sounds good|alright|all right)(?:\s+(?:then|please|the))?(?:\s+keep this as a normal chat thread)?|(?:the\s+)?keep this as a normal chat thread|let'?s keep this as a normal chat thread)\s*[.!]*\s*$",
    re.IGNORECASE,
)
EMBEDDED_COMMAND_TASK_PATTERN = re.compile(
    r"(?:give|show|share|copy|tell)\s+(?:me\s+)?(?:the\s+)?(?:exact\s+|manual\s+)?(?:powershell|cmd|command prompt|winget|choco|chocolatey|script|command)\s+(?:for|to)\s+(?P<task>.+)$|"
    r"what(?:'s| is)\s+(?:the\s+)?(?:exact\s+|manual\s+)?(?:powershell|cmd|command prompt|winget|choco|chocolatey|script|command)\s+(?:for|to)\s+(?P<task_alt>.+)$",
    re.IGNORECASE,
)
DEFINITION_LEAD_PATTERN = re.compile(
    r"^\s*(?:what\s+(?:is|are)\s+|define\s+|explain\s+|meaning of\s+)(?P<topic>.+?)\s*[?.!]*\s*$",
    re.IGNORECASE,
)
QUESTION_PATTERN = re.compile(
    r"^\s*(?:what|why|how|when|where|who|can|could|would|should|is|are|do|does|did|explain|define)\b|\?\s*$",
    re.IGNORECASE,
)
SEARCH_LEAD_PATTERN = re.compile(
    r"^\s*(?:please\s+)?(?:search(?:\s+for)?|look\s+up|lookup|find|tell\s+me|show\s+me|list|give\s+me(?:\s+(?:info|information))?(?:\s+(?:on|about))?)\s+(?P<topic>.+?)\s*$",
    re.IGNORECASE,
)
ASSISTANT_ARCHITECTURE_PATTERN = re.compile(
    r"\b(?:alexa|google assistant|google echo|echo|siri|desktop assistant|routine|routines|automation|automate|browser automation|selenium)\b",
    re.IGNORECASE,
)
OFFICIAL_DOWNLOAD_PATTERN = re.compile(
    r"\b(?:dll|driver|drivers|runtime|download|manual link|manual download|official site|official source|nvidia|intel|amd|directx|visual c\+\+)\b",
    re.IGNORECASE,
)
SPECIFIC_ISSUE_PATTERN = re.compile(
    r"\b(?:error|missing|was not found|not found|failed|cannot proceed|can't start|cannot start|not working|driver issue|driver missing|no internet|permission denied|blocked)\b",
    re.IGNORECASE,
)
CHAT_MODE_COMPLAINT_PATTERN = re.compile(
    r"\b(?:handle chat|normal chat|just chat|just answer|why still saying|why are you still saying|don't say|dont say)\b",
    re.IGNORECASE,
)
ENVIRONMENT_VARIABLE_PATTERN = re.compile(
    r"\b(?:(?:environment|enviroment|enviromnet)\s+(?:variable|variables|vairable|vairables)|env\s+(?:var|vars|variable|variables))\b",
    re.IGNORECASE,
)
SMALL_TALK_PATTERN = re.compile(
    r"^\s*(?:nice|cool|great|awesome|perfect|good|good one|thanks|thank you|thx|ok thanks|okay thanks|got it thanks)\s*[.!]*\s*$",
    re.IGNORECASE,
)
PRICE_QUERY_PATTERNS = (
    re.compile(r"^\s*(?P<query>.+?)\s+price(?:\s+(?:in\s+)?(?:rupees|rupee|rs|inr))?\s*[?.!]*$", re.IGNORECASE),
    re.compile(r"^\s*price\s+(?:of\s+)?(?P<query>.+?)\s*[?.!]*$", re.IGNORECASE),
    re.compile(r"^\s*how much is\s+(?P<query>.+?)\s*[?.!]*$", re.IGNORECASE),
    re.compile(r"^\s*how much does\s+(?P<query>.+?)\s+cost\s*[?.!]*$", re.IGNORECASE),
)
TIMER_REQUEST_PATTERNS = (
    re.compile(
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:set|start|create|make|run)\s+(?:a\s+)?timer\s+(?:for\s+)?(?P<amount>\d+)\s*(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)\s*(?:called|named)?\s*(?P<label>.*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?P<amount>\d+)\s*(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)\s+timer\s*(?:called|named)?\s*(?P<label>.*)$",
        re.IGNORECASE,
    ),
)
ALARM_REQUEST_PATTERNS = (
    re.compile(
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:set|create|add|make)\s+(?:an?\s+)?alarm\s+(?:for\s+)?(?P<time>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s*(?P<day>today|tomorrow)?\s*(?:called|named)?\s*(?P<label>.*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:wake\s+me\s+up\s+at)\s+(?P<time>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s*(?P<day>today|tomorrow)?\s*(?:called|named)?\s*(?P<label>.*)$",
        re.IGNORECASE,
    ),
)
RELATIVE_ALARM_REQUEST_PATTERNS = (
    re.compile(
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:set|create|add|make)\s+(?:an?\s+)?(?:alarm|alram)\s+(?:for|in|after|of)?\s*(?P<amount>\d+)\s*(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)\s*(?:from\s+now|later|afterwards|after)?\s*(?:called|named)?\s*(?P<label>.*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:wake\s+me\s+up\s+(?:in|after))\s+(?P<amount>\d+)\s*(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)\s*(?:called|named)?\s*(?P<label>.*)$",
        re.IGNORECASE,
    ),
)
ROUTINE_REQUEST_PATTERNS = (
    re.compile(
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:create|add|make|set)\s+(?:a\s+)?routine\s+(?:to\s+)?(?P<task>.+?)\s+(?P<schedule>every day|daily|every weekday|weekdays|every monday|every tuesday|every wednesday|every thursday|every friday|every saturday|every sunday)\s+at\s+(?P<time>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s*(?:called|named)?\s*(?P<label>.*)$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:create|add|make|set)\s+(?:a\s+)?routine\s+(?P<schedule>every day|daily|every weekday|weekdays|every monday|every tuesday|every wednesday|every thursday|every friday|every saturday|every sunday)\s+at\s+(?P<time>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)\s+(?:to\s+)?(?P<task>.+?)\s*(?:called|named)?\s*(?P<label>.*)$",
        re.IGNORECASE,
    ),
)
LIST_SCHEDULE_PATTERN = re.compile(
    r"\b(?:show|list|what(?:'s| is)|see)\s+(?:my\s+)?(?P<kind>timers|timer|alarms|alarm|routines|routine)(?:\s+(?:please|now))?\b",
    re.IGNORECASE,
)
CANCEL_SCHEDULE_PATTERN = re.compile(
    r"^\s*(?:cancel|delete|remove|stop)\s+(?:my\s+)?(?P<kind>timer|alarm|routine)?\s*(?P<query>.*)$",
    re.IGNORECASE,
)
CURRENT_TIME_PATTERN = re.compile(
    r"^\s*(?:what(?:'s| is)\s+(?:the\s+)?time|what\s+time\s+is\s+it|current\s+time|tell\s+me\s+(?:the\s+)?time)\s*[?.!]*$",
    re.IGNORECASE,
)
SELF_IMPROVEMENT_LIST_PATTERN = re.compile(
    r"^\s*(?:list|show|view|open|what(?:'s| is)\s+in)\s+(?:the\s+)?(?:self[- ]?improvements?|improvement ideas|upgrade ideas|improvement backlog|self[- ]?improvement backlog|internal backlog)\s*[?.!]*$",
    re.IGNORECASE,
)
SELF_IMPROVEMENT_REMOVE_PATTERN = re.compile(
    r"^\s*(?:remove|delete|drop|dismiss)\s+(?:the\s+)?(?:self[- ]?improvement|improvement idea|backlog item)\s+(?P<query>.+?)\s*[?.!]*$",
    re.IGNORECASE,
)
SELF_IMPROVEMENT_STATUS_PATTERNS = (
    re.compile(
        r"^\s*(?:mark|set|move)\s+(?:the\s+)?(?:self[- ]?improvement|improvement idea|backlog item)\s+(?P<query>.+?)\s+(?:as\s+)?(?P<status>planned|active|done|dismissed)\s*[?.!]*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?P<status>planned|active|done|dismissed)\s+(?:the\s+)?(?:self[- ]?improvement|improvement idea|backlog item)\s+(?P<query>.+?)\s*[?.!]*$",
        re.IGNORECASE,
    ),
)
SELF_IMPROVEMENT_CREATE_PATTERNS = (
    re.compile(
        r"^\s*(?:add|create|save|track|remember|learn from)\s+(?:a\s+|this\s+)?(?:self[- ]?improvement|improvement idea|upgrade idea|backlog item)\s+(?:to\s+)?(?P<instruction>.+?)\s*[?.!]*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:improve|upgrade|update|evolve)\s+(?:yourself|the assistant|this app|ctrl\s*\+?\s*you)\s+(?:to\s+|by\s+)?(?P<instruction>.+?)\s*[?.!]*$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:release|ship)\s+(?:your\s+own\s+)?update\s+(?:to\s+|for\s+)?(?P<instruction>.+?)\s*[?.!]*$",
        re.IGNORECASE,
    ),
)
SELF_IMPROVEMENT_OVERVIEW_PATTERN = re.compile(
    r"\b(?:what could you do better|what can you improve|how can you improve|how should you improve|self[- ]?improve|self[- ]?improvement|improve over time|learn from feedback|change your code on your own|update your code on your own|release your own update)\b",
    re.IGNORECASE,
)
BUILDER_ADD_TOOL_PATTERN = re.compile(
    r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:add|create|make|build|teach)\s+(?:a\s+)?(?:new\s+)?(?:tool|command|capability|functionality)\s+(?:for|to)\s+(?P<instruction>.+?)\s*$",
    re.IGNORECASE,
)
BUILDER_UPDATE_TOOL_PATTERN = re.compile(
    r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:update|edit|change|modify)\s+(?:the\s+)?(?:tool|command|capability)\s+(?P<query>.+?)\s+(?:to|so that)\s+(?P<instruction>.+?)\s*$",
    re.IGNORECASE,
)
BUILDER_REMOVE_TOOL_PATTERN = re.compile(
    r"^\s*(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?(?:remove|delete|forget)\s+(?:the\s+)?(?:tool|command|capability)\s+(?P<query>.+?)\s*$",
    re.IGNORECASE,
)
BUILDER_LIST_TOOLS_PATTERN = re.compile(
    r"^\s*(?:show|list|what(?:'s| is)|see)\s+(?:my\s+)?(?:custom\s+)?(?:tools|tool|commands|capabilities)\s*[?.!]*$",
    re.IGNORECASE,
)

LOCAL_CHAT_TOPICS: dict[str, dict[str, Any]] = {
    "assistant_identity": {
        "aliases": ("who are you", "what can you do", "what do you do"),
        "response": (
            "I am Ctrl + You, a Windows desktop assistant. We can chat normally, and when you ask for a desktop task, a fix, or a command, I can switch into the safest local action flow."
        ),
        "manual_steps": [
            "You can ask normal questions, ask about earlier messages, or tell me to open, change, or troubleshoot something on this PC.",
            "If you want the exact PowerShell, cmd, winget, or choco command for a task, ask for the exact command and I will surface it when I can.",
        ],
    },
    "user_identity": {
        "aliases": ("who am i", "who i am"),
        "response": (
            "I do not know who you are unless you tell me in this chat. I only have the current conversation and local PC context, not your personal identity."
        ),
        "manual_steps": [
            "If you want, tell me what name to use for you in this thread and I will follow it here.",
        ],
    },
    "stop_words": {
        "aliases": ("stop word", "stop words"),
        "response": (
            "Stop words are very common words such as 'the', 'is', 'and', or 'to' that many search and NLP pipelines "
            "ignore because they usually add little distinguishing meaning on their own."
        ),
        "manual_steps": [
            "They are often removed in keyword search, indexing, and simple text classification to reduce noise.",
            "Modern language models do not always drop them, because common words can still matter for grammar, tone, and meaning.",
        ],
    },
    "tokenization": {
        "aliases": ("tokenization", "tokenisation", "tokens", "token"),
        "response": (
            "Tokenization is the step where text gets split into smaller units, usually words, subwords, or punctuation pieces, "
            "so a search engine or language model can process it."
        ),
        "manual_steps": [
            "Simple pipelines split on spaces and punctuation, while modern AI models often use subword tokens.",
            "The exact tokenization method affects search quality, context length, and model cost.",
        ],
    },
    "stemming": {
        "aliases": ("stemming", "stemmer", "stem"),
        "response": (
            "Stemming trims words down to a rough root form, so 'playing', 'played', and 'plays' can all map closer to 'play'."
        ),
        "manual_steps": [
            "It is fast, but the resulting root can be a crude fragment rather than a clean dictionary word.",
            "Lemmatization is usually more accurate when you need grammatically correct base forms.",
        ],
    },
    "lemmatization": {
        "aliases": ("lemmatization", "lemmatisation", "lemma"),
        "response": (
            "Lemmatization converts words to their proper base form using language rules, so 'better' can map to 'good' and 'running' can map to 'run'."
        ),
        "manual_steps": [
            "It is usually cleaner than stemming, but it needs more language knowledge and can be slower.",
            "Use it when word meaning matters more than raw speed.",
        ],
    },
    "nlp": {
        "aliases": ("nlp", "natural language processing"),
        "response": (
            "NLP stands for Natural Language Processing. It is the set of techniques used to understand, search, classify, summarize, or generate human language."
        ),
        "manual_steps": [
            "Classic NLP includes tokenization, stop-word removal, stemming, lemmatization, and entity extraction.",
            "Modern NLP often combines those ideas with transformer models for richer reasoning and generation.",
        ],
    },
}


def _load_local_config_value(key_name: str) -> tuple[str, str]:
    for base in config_search_dirs():
        for name in CONFIG_NAMES:
            path = base / name
            if not path.exists():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8-sig"))
            except Exception:
                continue
            key = str(data.get(key_name, "")).strip()
            if key:
                return key, str(path)
    return "", ""


def _provider_config_path() -> Path:
    return runtime_data_dir() / "config.local.json"


def _load_provider_config() -> dict[str, Any]:
    path = _provider_config_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _write_provider_config(data: dict[str, Any]) -> Path:
    path = _provider_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def _mask_secret(value: str) -> str:
    secret = str(value or "").strip()
    if not secret:
        return ""
    if len(secret) <= 10:
        return f"{secret[:2]}...{secret[-2:]}"
    return f"{secret[:6]}...{secret[-4:]}"


def provider_key_settings() -> dict[str, Any]:
    config = _load_provider_config()
    items: dict[str, dict[str, Any]] = {}
    for provider, key_name in {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}.items():
        configured_key, source = _resolve_api_key(key_name)
        local_key = str(config.get(key_name, "")).strip()
        items[provider] = {
            "provider": provider,
            "key_name": key_name,
            "configured": bool(configured_key),
            "local_configured": bool(local_key),
            "source": source,
            "masked": _mask_secret(configured_key),
        }
    return {
        "config_path": str(_provider_config_path()),
        "providers": items,
        "restart_recommended": False,
    }


def _validate_provider_key(provider: str, api_key: str) -> dict[str, Any]:
    normalized = str(provider or "").strip().lower()
    key = str(api_key or "").strip()
    if normalized == "openai":
        if OpenAI is None:
            return {"available": False, "message": "openai is not installed.", "model": OPENAI_MODEL}
        try:
            OpenAI(api_key=key).models.retrieve(OPENAI_MODEL)
        except Exception as exc:
            return {"available": False, "message": _friendly_provider_error("openai", exc), "model": OPENAI_MODEL}
        return {"available": True, "message": "OpenAI key validated and ready.", "model": OPENAI_MODEL}

    if normalized == "gemini":
        if genai is None:
            return {"available": False, "message": "google-genai is not installed.", "model": GEMINI_MODEL}
        try:
            genai.Client(api_key=key).models.get(model=GEMINI_MODEL)
        except Exception as exc:
            return {"available": False, "message": _friendly_provider_error("gemini", exc), "model": GEMINI_MODEL}
        return {"available": True, "message": "Gemini key validated and ready.", "model": GEMINI_MODEL}

    return {"available": False, "message": "Unsupported provider.", "model": ""}


def save_provider_key(provider: str, api_key: str, clear: bool = False) -> dict[str, Any]:
    normalized = str(provider or "").strip().lower()
    key_names = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY"}
    if normalized not in key_names:
        raise ValueError("Supported providers are openai and gemini.")

    key_name = key_names[normalized]
    config = _load_provider_config()
    if clear:
        config.pop(key_name, None)
    else:
        cleaned = str(api_key or "").strip()
        if not cleaned:
            raise ValueError("API key cannot be empty.")
        validation = _validate_provider_key(normalized, cleaned)
        if not validation.get("available"):
            raise ValueError(str(validation.get("message") or f"{normalized.title()} API key is not valid."))
        config[key_name] = cleaned

    path = _write_provider_config(config)
    _clear_runtime_error(normalized)
    bucket = _PROVIDER_VALIDATION.setdefault(normalized, {"available": None, "message": "", "at": 0.0})
    bucket["available"] = None
    bucket["message"] = ""
    bucket["at"] = 0.0
    status = _provider_status(normalized)
    return {
        "provider": normalized,
        "key_name": key_name,
        "config_path": str(path),
        "configured": not clear,
        "masked": _mask_secret(config.get(key_name, "")),
        "status": status,
        "restart_recommended": True,
        "message": (
            f"{normalized.title()} API key integrated successfully."
            if status.get("available")
            else f"{normalized.title()} API key saved, but provider is not ready yet."
        ),
    }


def _resolve_api_key(key_name: str) -> tuple[str, str]:
    config_key, config_source = _load_local_config_value(key_name)
    if config_key:
        return config_key, config_source

    env_key = os.getenv(key_name, "").strip()
    if env_key:
        return env_key, "environment"

    return "", ""


def _remember_runtime_error(provider: str, message: str) -> None:
    bucket = _RUNTIME_ERRORS.setdefault(provider, {"message": None, "at": 0.0})
    bucket["message"] = message.strip() or f"{provider.title()} is temporarily unavailable."
    bucket["at"] = time.monotonic()


def _recent_runtime_error(provider: str) -> str | None:
    bucket = _RUNTIME_ERRORS.get(provider)
    if not bucket:
        return None
    message = str(bucket.get("message") or "").strip()
    if not message:
        return None
    if time.monotonic() - float(bucket.get("at") or 0.0) > RUNTIME_ERROR_TTL_SECONDS:
        return None
    return message


def _clear_runtime_error(provider: str) -> None:
    bucket = _RUNTIME_ERRORS.setdefault(provider, {"message": None, "at": 0.0})
    bucket["message"] = None
    bucket["at"] = 0.0


def _remember_provider_validation(provider: str, available: bool, message: str) -> None:
    bucket = _PROVIDER_VALIDATION.setdefault(provider, {"available": None, "message": "", "at": 0.0})
    bucket["available"] = available
    bucket["message"] = message.strip()
    bucket["at"] = time.monotonic()


def _recent_provider_validation(provider: str) -> tuple[bool, str] | None:
    bucket = _PROVIDER_VALIDATION.get(provider)
    if not bucket:
        return None
    available = bucket.get("available")
    message = str(bucket.get("message") or "").strip()
    if available is None or not message:
        return None
    if time.monotonic() - float(bucket.get("at") or 0.0) > PROVIDER_VALIDATION_TTL_SECONDS:
        return None
    return bool(available), message


def _remember_voice_engine_validation(engine: str, available: bool, message: str) -> None:
    bucket = _VOICE_ENGINE_VALIDATION.setdefault(engine, {"available": None, "message": "", "at": 0.0})
    bucket["available"] = available
    bucket["message"] = message.strip()
    bucket["at"] = time.monotonic()


def _recent_voice_engine_validation(engine: str) -> tuple[bool, str] | None:
    bucket = _VOICE_ENGINE_VALIDATION.get(engine)
    if not bucket:
        return None
    available = bucket.get("available")
    message = str(bucket.get("message") or "").strip()
    if available is None or not message:
        return None
    if time.monotonic() - float(bucket.get("at") or 0.0) > VOICE_ENGINE_VALIDATION_TTL_SECONDS:
        return None
    return bool(available), message


def _friendly_provider_error(provider: str, exc: Exception | str) -> str:
    raw = str(exc or "").strip()
    lowered = raw.lower()

    if provider == "openai":
        if "invalid_api_key" in lowered or "incorrect api key" in lowered:
            return "OpenAI request failed: invalid API key."
        if "insufficient_quota" in lowered or "quota" in lowered:
            return "OpenAI request failed: API quota or billing is unavailable."
        if "rate limit" in lowered or "429" in lowered:
            return "OpenAI request failed: rate limit reached."
        if "503" in lowered or "overloaded" in lowered or "temporarily unavailable" in lowered:
            return "OpenAI is temporarily under heavy demand. Please retry in a moment."
    if provider == "gemini":
        if "api key expired" in lowered:
            return "Gemini request failed: API key expired."
        if "invalid api key" in lowered or "permission denied" in lowered:
            return "Gemini request failed: invalid API key."
        if "quota" in lowered or "429" in lowered:
            return "Gemini request failed: rate limit reached."
        if "503" in lowered or "unavailable" in lowered or "high demand" in lowered:
            return "Gemini is currently under high demand. Please retry in a moment."

    return raw or f"{provider.title()} is temporarily unavailable."


def _normalize_provider_preference(value: str | None) -> str:
    candidate = str(value or "auto").strip().lower()
    if candidate in SUPPORTED_PROVIDER_PREFERENCES:
        return candidate
    return "auto"


def _local_status(message: str = "Local assistant ready.") -> dict[str, Any]:
    return {
        "available": True,
        "provider": "local",
        "message": message,
        "model": "local-fallback",
    }


def _online_db_status() -> dict[str, Any]:
    return {
        "available": True,
        "provider": "online_db",
        "message": "Online DB mode is ready. It uses free web knowledge/search before paid models.",
        "model": "online-search",
    }


def _get_gemini_client() -> tuple[Any | None, str]:
    if genai is None:
        return None, "google-genai is not installed."

    key, source = _resolve_api_key("GEMINI_API_KEY")
    if not key:
        return None, "GEMINI_API_KEY is not configured."

    try:
        return genai.Client(api_key=key), f"Gemini configured via {source}."
    except Exception as exc:
        return None, f"Gemini initialization failed: {exc}"


def _get_openai_client() -> tuple[Any | None, str]:
    if OpenAI is None:
        return None, "openai is not installed."

    key, source = _resolve_api_key("OPENAI_API_KEY")
    if not key:
        return None, "OPENAI_API_KEY is not configured."

    try:
        return OpenAI(api_key=key), f"OpenAI configured via {source}."
    except Exception as exc:
        return None, f"OpenAI initialization failed: {exc}"


def _provider_status(provider: str) -> dict[str, Any]:
    if provider == "local":
        return _local_status()
    if provider == "online_db":
        return _online_db_status()

    if provider == "openai":
        runtime_error = _recent_runtime_error("openai")
        client, message = _get_openai_client()
        cached_validation = _recent_provider_validation("openai")
        if cached_validation is not None:
            available, cached_message = cached_validation
            return {
                "available": available,
                "provider": "openai",
                "message": cached_message,
                "model": OPENAI_MODEL,
            }
        if runtime_error and client is None:
            return {
                "available": False,
                "provider": "openai",
                "message": runtime_error,
                "model": OPENAI_MODEL,
            }
        if client is None:
            return {
                "available": False,
                "provider": "openai",
                "message": message,
                "model": OPENAI_MODEL,
            }
        try:
            client.models.retrieve(OPENAI_MODEL)
        except Exception as exc:
            validation_error = _friendly_provider_error("openai", exc)
            _remember_runtime_error("openai", validation_error)
            _remember_provider_validation("openai", False, validation_error)
            return {
                "available": False,
                "provider": "openai",
                "message": validation_error,
                "model": OPENAI_MODEL,
            }

        _clear_runtime_error("openai")
        validated_message = message.replace("configured", "validated")
        _remember_provider_validation("openai", True, validated_message)
        return {
            "available": True,
            "provider": "openai",
            "message": validated_message,
            "model": OPENAI_MODEL,
        }

    runtime_error = _recent_runtime_error("gemini")
    cached_validation = _recent_provider_validation("gemini")
    if cached_validation is not None:
        available, cached_message = cached_validation
        return {
            "available": available,
            "provider": provider,
            "message": cached_message,
            "model": GEMINI_MODEL,
        }

    client, message = _get_gemini_client()
    if runtime_error and client is None:
        return {
            "available": False,
            "provider": provider,
            "message": runtime_error,
            "model": GEMINI_MODEL,
        }
    if client is None:
        return {
            "available": False,
            "provider": provider,
            "message": message,
            "model": GEMINI_MODEL,
        }
    try:
        client.models.get(model=GEMINI_MODEL)
    except Exception as exc:
        validation_error = _friendly_provider_error("gemini", exc)
        _remember_runtime_error("gemini", validation_error)
        _remember_provider_validation("gemini", False, validation_error)
        return {
            "available": False,
            "provider": provider,
            "message": validation_error,
            "model": GEMINI_MODEL,
        }

    _clear_runtime_error("gemini")
    validated_message = message.replace("configured", "validated")
    _remember_provider_validation("gemini", True, validated_message)
    return {
        "available": True,
        "provider": provider,
        "message": validated_message,
        "model": GEMINI_MODEL,
    }


def _resolve_provider(preference: str | None) -> tuple[str, dict[str, Any], dict[str, dict[str, Any]]]:
    normalized = _normalize_provider_preference(preference)
    statuses = {
        "online_db": _provider_status("online_db"),
        "openai": _provider_status("openai"),
        "gemini": _provider_status("gemini"),
        "local": _provider_status("local"),
    }

    if normalized in {"openai", "gemini", "local", "online_db"}:
        selected = normalized
    else:
        if statuses["online_db"]["available"]:
            selected = "online_db"
        else:
            selected = "local"
            for candidate in REMOTE_PROVIDER_ORDER:
                if statuses[candidate]["available"]:
                    selected = candidate
                    break

    selected_status = statuses[selected]
    if normalized == "auto" and not selected_status["available"]:
        selected = "local"
        selected_status = statuses["local"]

    return selected, selected_status, statuses


def _normalize_tts_engine(value: str | None) -> str:
    candidate = str(value or DEFAULT_TTS_ENGINE or "auto").strip().lower()
    if candidate in SUPPORTED_TTS_ENGINES:
        return candidate
    return "auto"


def _ordered_unique(values: list[str]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for value in values:
        if not value or value in seen:
            continue
        ordered.append(value)
        seen.add(value)
    return ordered


def _voice_language_hint(voice_profile: str) -> str:
    normalized = str(voice_profile or "neutral").strip().lower()
    if normalized in {"japanese_bright", "tokyo_student", "anime_companion"}:
        return "ja-JP"
    if normalized == "british_lady":
        return "en-GB"
    return "en-US"


def _tts_profile_engine_order(voice_profile: str) -> list[str]:
    normalized = str(voice_profile or "neutral").strip().lower()
    if normalized in {"japanese_bright", "tokyo_student", "anime_companion"}:
        return ["aivis", "xtts", "chatterbox", "openai"]
    if normalized in {"cozy_streamer", "soft_english", "warm_storyteller", "cinematic_heroine"}:
        return ["chatterbox", "xtts", "openai"]
    if normalized in {"space_captain", "calm_mentor", "radio_host", "deep_presenter", "noir_detective", "fantasy_guardian"}:
        return ["orca", "xtts", "openai"]
    if normalized in {"friendly_student", "crisp_operator", "polished_assistant", "neutral", "british_lady", "mecha_pilot"}:
        return ["xtts", "melo", "openai"]
    return ["xtts", "openai"]


def _resolve_tts_engine_chain(
    voice_engine: str,
    voice_profile: str,
    provider_statuses: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
    normalized = _normalize_tts_engine(voice_engine)
    if normalized == "browser":
        return []
    if normalized != "auto":
        return [normalized]

    engine_statuses = _all_voice_engine_statuses(provider_statuses)
    default_engine = _normalize_tts_engine(DEFAULT_TTS_ENGINE)
    chain: list[str] = []
    if default_engine not in {"auto", "browser"} and engine_statuses.get(default_engine, {}).get("available"):
        chain.append(default_engine)
    for candidate in _tts_profile_engine_order(voice_profile):
        if engine_statuses.get(candidate, {}).get("available"):
            chain.append(candidate)
    if engine_statuses.get("openai", {}).get("available"):
        chain.append("openai")
    return _ordered_unique(chain)


def _audio_data_url(audio_bytes: bytes, mime_type: str = "audio/mpeg") -> str:
    encoded_audio = base64.b64encode(audio_bytes).decode("ascii")
    return f"data:{mime_type};base64,{encoded_audio}"


def _guess_audio_mime_type(path: str) -> str:
    suffix = Path(path).suffix.lower()
    if suffix == ".wav":
        return "audio/wav"
    if suffix == ".ogg":
        return "audio/ogg"
    if suffix in {".m4a", ".mp4"}:
        return "audio/mp4"
    return "audio/mpeg"


def _coerce_text_to_int(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    candidate = str(value or "").strip()
    if candidate and candidate.lstrip("-").isdigit():
        return int(candidate)
    return None


def _extract_first_style_id(payload: Any) -> int | None:
    if isinstance(payload, list):
        for item in payload:
            candidate = _extract_first_style_id(item)
            if candidate is not None:
                return candidate
        return None

    if isinstance(payload, dict):
        for key in ("styles", "speaker_styles", "speakers", "style_infos"):
            if key in payload:
                candidate = _extract_first_style_id(payload.get(key))
                if candidate is not None:
                    return candidate
        for key in ("style_id", "speaker_id", "id"):
            candidate = _coerce_text_to_int(payload.get(key))
            if candidate is not None:
                return candidate

    return None


def _request_url_bytes(
    url: str,
    *,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = EXTERNAL_TTS_TIMEOUT_SECONDS,
) -> tuple[bytes, str]:
    request = urllib.request.Request(
        url,
        data=data,
        headers=headers or {},
        method=method,
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        return response.read(), content_type


def _request_json(
    url: str,
    *,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = EXTERNAL_TTS_TIMEOUT_SECONDS,
) -> Any:
    request_headers = {"Accept": "application/json", **(headers or {})}
    body = b"" if method.upper() in {"POST", "PUT", "PATCH"} else None
    if payload is not None:
        request_headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    raw, _content_type = _request_url_bytes(
        url,
        method=method,
        data=body,
        headers=request_headers,
        timeout=timeout,
    )
    return json.loads(raw.decode("utf-8"))


def _generic_tts_env_prefix(engine: str) -> str:
    return engine.upper().replace("-", "_")


def _generic_tts_label(engine: str) -> str:
    return TTS_ENGINE_LABELS.get(engine, engine.replace("_", " ").title())


def _generic_tts_configuration_source(engine: str) -> str:
    prefix = _generic_tts_env_prefix(engine)
    if str(os.getenv(f"CTRL_YOU_{prefix}_TTS_CMD", "")).strip():
        return "command"
    if str(os.getenv(f"CTRL_YOU_{prefix}_TTS_URL", "")).strip():
        return "endpoint"
    if str(os.getenv(f"CTRL_YOU_{prefix}_BASE_URL", "")).strip():
        return "base_url"
    return ""


def _generic_tts_is_configured(engine: str) -> bool:
    return bool(_generic_tts_configuration_source(engine))


def _configured_generic_tts_endpoint(engine: str) -> str:
    prefix = _generic_tts_env_prefix(engine)
    explicit = str(os.getenv(f"CTRL_YOU_{prefix}_TTS_URL", "")).strip()
    if explicit:
        return explicit
    base_url = str(os.getenv(f"CTRL_YOU_{prefix}_BASE_URL", "")).strip().rstrip("/")
    if not base_url:
        return ""
    if engine == "azure_container":
        return f"{base_url}/cognitiveservices/v1"
    return f"{base_url}/synthesize"


def _tts_command_template(engine: str) -> str:
    prefix = _generic_tts_env_prefix(engine)
    return str(os.getenv(f"CTRL_YOU_{prefix}_TTS_CMD", "")).strip()


def _configured_generic_tts_message(engine: str) -> str:
    prefix = _generic_tts_env_prefix(engine)
    label = _generic_tts_label(engine)
    return (
        f"{label} is not configured yet. Set CTRL_YOU_{prefix}_TTS_CMD, "
        f"CTRL_YOU_{prefix}_TTS_URL, or CTRL_YOU_{prefix}_BASE_URL, "
        "or switch the voice engine back to Auto or OpenAI."
    )


def _aivis_status() -> dict[str, Any]:
    cached = _recent_voice_engine_validation("aivis")
    if cached is not None:
        available, message = cached
        return {
            "engine": "aivis",
            "available": available,
            "configured": True,
            "message": message,
            "label": TTS_ENGINE_LABELS["aivis"],
        }

    try:
        payload = _request_json(f"{AIVIS_BASE_URL}/speakers", timeout=min(AIVIS_TIMEOUT_SECONDS, 2.2))
        available = isinstance(payload, list) and len(payload) > 0 or isinstance(payload, dict)
    except Exception:
        available = False

    message = (
        f"AivisSpeech is reachable at {AIVIS_BASE_URL}."
        if available
        else f"AivisSpeech is not reachable at {AIVIS_BASE_URL}. Start the local engine to use it."
    )
    _remember_voice_engine_validation("aivis", available, message)
    return {
        "engine": "aivis",
        "available": available,
        "configured": True,
        "message": message,
        "label": TTS_ENGINE_LABELS["aivis"],
    }


def _voice_engine_status(engine: str, provider_statuses: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    normalized = _normalize_tts_engine(engine)
    label = TTS_ENGINE_LABELS.get(normalized, normalized.replace("_", " ").title())

    if normalized == "browser":
        return {
            "engine": "browser",
            "available": True,
            "configured": True,
            "message": "Windows or browser speech is handled directly in the desktop app.",
            "label": label,
        }

    if normalized == "auto":
        statuses = _all_voice_engine_statuses(provider_statuses, include_auto=False)
        usable = [item["label"] for key, item in statuses.items() if key not in {"auto", "browser"} and item.get("available")]
        if usable:
            message = f"Auto voice routing will use the first available engine: {', '.join(usable[:3])}."
        else:
            message = "Auto voice routing will fall back to browser speech if no configured backend voice engine is available."
        return {
            "engine": "auto",
            "available": True,
            "configured": True,
            "message": message,
            "label": label,
        }

    if normalized == "openai":
        statuses = provider_statuses or {"openai": _provider_status("openai")}
        openai_status = statuses.get("openai") or _provider_status("openai")
        return {
            "engine": "openai",
            "available": bool(openai_status.get("available")),
            "configured": bool(openai_status.get("available")),
            "message": str(openai_status.get("message") or "OpenAI voice status unavailable."),
            "label": label,
        }

    if normalized == "aivis":
        return _aivis_status()

    if normalized in {"chatterbox", "xtts", "melo", "orca", "azure_container"}:
        configured = _generic_tts_is_configured(normalized)
        source = _generic_tts_configuration_source(normalized)
        message = (
            f"{label} is configured via {source.replace('_', ' ')}."
            if configured
            else _configured_generic_tts_message(normalized)
        )
        return {
            "engine": normalized,
            "available": configured,
            "configured": configured,
            "message": message,
            "label": label,
        }

    return {
        "engine": normalized,
        "available": False,
        "configured": False,
        "message": f"{label} is not supported in this build.",
        "label": label,
    }


def _all_voice_engine_statuses(
    provider_statuses: dict[str, dict[str, Any]] | None = None,
    *,
    include_auto: bool = True,
) -> dict[str, dict[str, Any]]:
    statuses: dict[str, dict[str, Any]] = {}
    engines = ["aivis", "chatterbox", "xtts", "melo", "orca", "azure_container", "openai", "browser"]
    if include_auto:
        engines.insert(0, "auto")
    for engine in engines:
        statuses[engine] = _voice_engine_status(engine, provider_statuses)
    return statuses


def _run_configured_tts_command(engine: str, text: str, voice_profile: str) -> dict[str, str]:
    template = _tts_command_template(engine)
    if not template:
        raise RuntimeError(_configured_generic_tts_message(engine))

    label = _generic_tts_label(engine)
    voice = str(os.getenv(f"CTRL_YOU_{_generic_tts_env_prefix(engine)}_VOICE", "")).strip()
    speaker = str(os.getenv(f"CTRL_YOU_{_generic_tts_env_prefix(engine)}_SPEAKER", "")).strip()
    with tempfile.TemporaryDirectory(prefix=f"ctrl-you-{engine}-") as temp_dir:
        output_path = os.path.join(temp_dir, f"{engine}.wav")
        command = template.format(
            text=text.replace('"', '\\"'),
            text_base64=base64.b64encode(text.encode("utf-8")).decode("ascii"),
            output=output_path,
            voice_profile=voice_profile,
            voice=voice,
            speaker=speaker,
            language=_voice_language_hint(voice_profile),
        )
        try:
            completed = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=EXTERNAL_TTS_TIMEOUT_SECONDS,
                check=True,
            )
        except subprocess.CalledProcessError as exc:
            output = (exc.stderr or exc.stdout or "").strip()
            raise RuntimeError(output or f"{label} command failed.") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"{label} command timed out.") from exc

        if not os.path.exists(output_path):
            command_output = (completed.stdout or completed.stderr or "").strip()
            raise RuntimeError(command_output or f"{label} did not create an audio file.")

        audio_bytes = Path(output_path).read_bytes()
        if not audio_bytes:
            raise RuntimeError(f"{label} created an empty audio file.")

        return {
            "provider": "local",
            "engine": engine,
            "model": f"{label} command",
            "audio_data": _audio_data_url(audio_bytes, _guess_audio_mime_type(output_path)),
            "message": f"{label} generated the voice reply locally.",
        }


def _extract_audio_data_from_payload(payload: Any, default_mime_type: str = "audio/mpeg") -> tuple[str, str]:
    if not isinstance(payload, dict):
        raise RuntimeError("The voice engine returned an unexpected response payload.")

    direct_audio = str(payload.get("audio_data") or "").strip()
    if direct_audio.startswith("data:audio/"):
        return direct_audio, str(payload.get("model") or "").strip()

    base64_audio = (
        str(payload.get("audio_base64") or "").strip()
        or str(payload.get("audio") or "").strip()
        or str(payload.get("wav_base64") or "").strip()
        or str(payload.get("mp3_base64") or "").strip()
    )
    if not base64_audio:
        raise RuntimeError("The voice engine returned no audio data.")

    try:
        audio_bytes = base64.b64decode(base64_audio)
    except Exception as exc:
        raise RuntimeError("The voice engine returned invalid base64 audio.") from exc

    mime_type = str(payload.get("mime_type") or default_mime_type).strip() or default_mime_type
    return _audio_data_url(audio_bytes, mime_type), str(payload.get("model") or "").strip()


def _synthesize_generic_http_engine(engine: str, text: str, voice_profile: str) -> dict[str, str]:
    command_template = _tts_command_template(engine)
    if command_template:
        return _run_configured_tts_command(engine, text, voice_profile)

    endpoint = _configured_generic_tts_endpoint(engine)
    if not endpoint:
        raise RuntimeError(_configured_generic_tts_message(engine))

    prefix = _generic_tts_env_prefix(engine)
    payload = {
        "text": text,
        "voice_profile": voice_profile,
        "profile": voice_profile,
        "language": _voice_language_hint(voice_profile),
        "voice": str(os.getenv(f"CTRL_YOU_{prefix}_VOICE", "")).strip(),
        "speaker": str(os.getenv(f"CTRL_YOU_{prefix}_SPEAKER", "")).strip(),
        "format": str(os.getenv(f"CTRL_YOU_{prefix}_FORMAT", "mp3")).strip() or "mp3",
    }
    payload = {key: value for key, value in payload.items() if value not in {"", None}}
    label = _generic_tts_label(engine)

    try:
        if engine == "azure_container":
            voice_name = str(os.getenv("CTRL_YOU_AZURE_CONTAINER_VOICE", "en-US-JennyNeural")).strip() or "en-US-JennyNeural"
            ssml = (
                "<speak version=\"1.0\" xml:lang=\"en-US\">"
                f"<voice name=\"{voice_name}\">{html.escape(text)}</voice>"
                "</speak>"
            )
            audio_bytes, content_type = _request_url_bytes(
                endpoint,
                method="POST",
                data=ssml.encode("utf-8"),
                headers={
                    "Content-Type": "application/ssml+xml",
                    "X-Microsoft-OutputFormat": "audio-16khz-64kbitrate-mono-mp3",
                    "User-Agent": "CTRL+YOU",
                    "Accept": "audio/mpeg",
                },
                timeout=EXTERNAL_TTS_TIMEOUT_SECONDS,
            )
            return {
                "provider": "local",
                "engine": engine,
                "model": label,
                "audio_data": _audio_data_url(audio_bytes, content_type or "audio/mpeg"),
                "message": f"{label} generated the voice reply.",
            }

        raw, content_type = _request_url_bytes(
            endpoint,
            method="POST",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Accept": "application/json, audio/*",
                "Content-Type": "application/json",
            },
            timeout=EXTERNAL_TTS_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        raise RuntimeError(f"{label} could not be reached.") from exc

    if content_type.startswith("audio/"):
        return {
            "provider": "local",
            "engine": engine,
            "model": label,
            "audio_data": _audio_data_url(raw, content_type),
            "message": f"{label} generated the voice reply.",
        }

    try:
        payload_data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"{label} returned an unsupported response.") from exc

    audio_data, model = _extract_audio_data_from_payload(payload_data)
    return {
        "provider": "local",
        "engine": engine,
        "model": model or label,
        "audio_data": audio_data,
        "message": f"{label} generated the voice reply.",
    }


def _resolve_aivis_speaker_id() -> int:
    configured = (
        str(os.getenv("CTRL_YOU_AIVIS_SPEAKER", "")).strip()
        or str(os.getenv("CTRL_YOU_AIVIS_STYLE_ID", "")).strip()
    )
    configured_id = _coerce_text_to_int(configured)
    if configured_id is not None:
        return configured_id

    try:
        payload = _request_json(f"{AIVIS_BASE_URL}/speakers", timeout=AIVIS_TIMEOUT_SECONDS)
    except Exception:
        return 1

    return _extract_first_style_id(payload) or 1


def _synthesize_aivis_speech(text: str, voice_profile: str) -> dict[str, str]:
    speaker_id = _resolve_aivis_speaker_id()
    query_url = f"{AIVIS_BASE_URL}/audio_query?text={urllib.parse.quote(text)}&speaker={speaker_id}"
    synthesis_url = f"{AIVIS_BASE_URL}/synthesis?speaker={speaker_id}"

    try:
        query_payload = _request_json(
            query_url,
            method="POST",
            headers={"Accept": "application/json"},
            timeout=AIVIS_TIMEOUT_SECONDS,
        )
        if isinstance(query_payload, dict):
            if voice_profile in {"japanese_bright", "tokyo_student", "anime_companion"}:
                query_payload["speedScale"] = max(0.95, float(query_payload.get("speedScale", 1.0)))
                query_payload["pitchScale"] = float(query_payload.get("pitchScale", 0.0)) + 0.03
            audio_bytes, content_type = _request_url_bytes(
                synthesis_url,
                method="POST",
                data=json.dumps(query_payload).encode("utf-8"),
                headers={
                    "Accept": "audio/wav",
                    "Content-Type": "application/json",
                },
                timeout=AIVIS_TIMEOUT_SECONDS,
            )
    except Exception as exc:
        raise RuntimeError(
            "AivisSpeech is not reachable right now. Start the local AivisSpeech engine or switch the voice engine back to Auto or OpenAI."
        ) from exc

    return {
        "provider": "local",
        "engine": "aivis",
        "model": "AivisSpeech",
        "audio_data": _audio_data_url(audio_bytes, content_type or "audio/wav"),
        "message": "AivisSpeech generated the voice reply locally.",
    }


def _synthesize_openai_speech(text: str, voice_profile: str) -> dict[str, str]:
    client, message = _get_openai_client()
    if client is None:
        raise RuntimeError(message or "OpenAI voice generation is not available.")

    preferred_voice = OPENAI_TTS_VOICE_BY_PROFILE.get(voice_profile, OPENAI_TTS_VOICE)
    preferred_instructions = OPENAI_TTS_INSTRUCTIONS_BY_PROFILE.get(voice_profile, "")
    voices_to_try: list[str] = [preferred_voice]
    if preferred_voice != OPENAI_TTS_VOICE:
        voices_to_try.append(OPENAI_TTS_VOICE)

    audio_bytes = b""
    for voice_name in voices_to_try:
        request_payload: dict[str, Any] = {
            "model": OPENAI_TTS_MODEL,
            "voice": voice_name,
            "input": text,
            "response_format": "mp3",
        }
        if preferred_instructions:
            request_payload["instructions"] = preferred_instructions
        try:
            response = client.audio.speech.create(**request_payload)
            audio_bytes = response.read()
            break
        except TypeError:
            if "instructions" not in request_payload:
                if voice_name == voices_to_try[-1]:
                    friendly_error = _friendly_provider_error("openai", "OpenAI voice generation request failed.")
                    _remember_runtime_error("openai", friendly_error)
                    raise RuntimeError(friendly_error)
                continue
            request_payload.pop("instructions", None)
            try:
                response = client.audio.speech.create(**request_payload)
                audio_bytes = response.read()
                break
            except Exception as exc:
                if voice_name == voices_to_try[-1]:
                    friendly_error = _friendly_provider_error("openai", exc)
                    _remember_runtime_error("openai", friendly_error)
                    raise RuntimeError(friendly_error) from exc
        except Exception as exc:
            if voice_name == voices_to_try[-1]:
                friendly_error = _friendly_provider_error("openai", exc)
                _remember_runtime_error("openai", friendly_error)
                raise RuntimeError(friendly_error) from exc

    if not audio_bytes:
        raise RuntimeError("No voice audio was generated.")

    _clear_runtime_error("openai")
    return {
        "provider": "openai",
        "engine": "openai",
        "model": OPENAI_TTS_MODEL,
        "audio_data": _audio_data_url(audio_bytes, "audio/mpeg"),
        "message": message,
    }


def _synthesize_with_engine(engine: str, text: str, voice_profile: str) -> dict[str, str]:
    if engine == "openai":
        return _synthesize_openai_speech(text, voice_profile)
    if engine == "aivis":
        return _synthesize_aivis_speech(text, voice_profile)
    if engine in {"chatterbox", "xtts", "melo", "orca", "azure_container"}:
        return _synthesize_generic_http_engine(engine, text, voice_profile)
    raise RuntimeError(f"Unsupported voice engine: {engine}")


def assistant_status(provider_preference: str = "auto") -> dict[str, Any]:
    normalized = _normalize_provider_preference(provider_preference)
    _selected, selected_status, statuses = _resolve_provider(provider_preference)
    voice_engine_statuses = _all_voice_engine_statuses(statuses)
    if normalized in {"openai", "gemini", "online_db"}:
        explicit_status = statuses[normalized]
        return {
            "available": explicit_status["available"],
            "provider": normalized,
            "message": explicit_status["message"],
            "model": explicit_status["model"],
            "preferred_provider": normalized,
            "providers": statuses,
            "voice_engines": voice_engine_statuses,
        }

    if normalized == "local":
        local_status = statuses["local"]
        return {
            "available": local_status["available"],
            "provider": "local",
            "message": local_status["message"],
            "model": local_status["model"],
            "preferred_provider": normalized,
            "providers": statuses,
            "voice_engines": voice_engine_statuses,
        }

    return {
        "available": selected_status["available"],
        "provider": _selected,
        "message": selected_status["message"],
        "model": selected_status["model"],
        "preferred_provider": normalized,
        "providers": statuses,
        "voice_engines": voice_engine_statuses,
    }


def _encode_powershell_script(script: str) -> str:
    return base64.b64encode(script.encode("utf-16le")).decode("ascii")


def _extract_text_with_windows_ocr(image_bytes: bytes, mime_type: str) -> str:
    if os.name != "nt":
        raise RuntimeError("Windows OCR fallback is only available on Windows.")

    suffix = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/webp": ".webp",
        "image/bmp": ".bmp",
    }.get(str(mime_type or "").lower(), ".png")

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as handle:
            handle.write(image_bytes)
            temp_path = handle.name

        env = os.environ.copy()
        env["CTRL_YOU_OCR_IMAGE_PATH"] = temp_path
        process = subprocess.run(
            [
                "powershell.exe",
                "-NoLogo",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-EncodedCommand",
                _encode_powershell_script(WINDOWS_OCR_SCRIPT),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=30,
            env=env,
            check=False,
        )

        stdout = (process.stdout or "").strip()
        stderr = (process.stderr or "").strip()
        if process.returncode != 0:
            detail = stderr or stdout or "Windows OCR could not read this screenshot."
            raise RuntimeError(detail)
        if not stdout:
            raise RuntimeError("Windows OCR did not find readable text in the screenshot.")
        return stdout
    finally:
        if temp_path:
            try:
                os.unlink(temp_path)
            except OSError:
                pass


def _extract_image_text_with_local_fallback(image_bytes: bytes, mime_type: str, reason: str) -> str:
    try:
        return _extract_text_with_windows_ocr(image_bytes, mime_type)
    except RuntimeError as exc:
        message = reason.strip() or "Image analysis is not available."
        raise RuntimeError(f"{message} Windows OCR fallback also failed: {exc}") from exc


def extract_error_text_from_image(
    image_bytes: bytes,
    mime_type: str,
    context: str = "",
    provider_preference: str = "auto",
) -> str:
    provider, _status, _statuses = _resolve_provider(provider_preference)
    if provider == "local":
        return _extract_image_text_with_local_fallback(
            image_bytes,
            mime_type,
            "No remote image-reading provider is currently available.",
        )

    prompt = (
        "You are reading a Windows troubleshooting screenshot.\n"
        "Extract the exact visible error text, warning text, or setup/problem text from this image.\n"
        "If multiple lines are relevant, return the most important text first and keep it concise.\n"
        "Do not add markdown, bullets, or explanation. Return plain text only.\n"
    )
    if context.strip():
        prompt += f"User context: {context.strip()}\n"

    if provider == "openai":
        client, message = _get_openai_client()
        if client is None:
            raise RuntimeError(message or "OpenAI image analysis is not available.")

        encoded_image = base64.b64encode(image_bytes).decode("ascii")
        try:
            response = client.responses.create(
                model=OPENAI_MODEL,
                input=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": prompt},
                            {"type": "input_image", "image_url": f"data:{mime_type};base64,{encoded_image}"},
                        ],
                    }
                ],
            )
        except Exception as exc:
            _remember_runtime_error("openai", f"OpenAI request failed: {exc}")
            return _extract_image_text_with_local_fallback(
                image_bytes,
                mime_type,
                f"OpenAI could not read this screenshot: {exc}",
            )

        extracted = (getattr(response, "output_text", "") or "").strip()
        if not extracted:
            return _extract_image_text_with_local_fallback(
                image_bytes,
                mime_type,
                "OpenAI did not extract readable text from the screenshot.",
            )
        _clear_runtime_error("openai")
        return extracted

    client, message = _get_gemini_client()
    if client is None or genai_types is None:
        raise RuntimeError(message or "Gemini image analysis is not available.")

    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL,
            contents=[
                prompt,
                genai_types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
            ],
        )
    except Exception as exc:
        if genai_errors is not None and isinstance(exc, genai_errors.ClientError):
            _remember_runtime_error("gemini", f"Gemini request failed: {exc}")
            return _extract_image_text_with_local_fallback(
                image_bytes,
                mime_type,
                f"Gemini could not read this screenshot: {exc}",
            )
        _remember_runtime_error("gemini", f"Gemini screenshot analysis failed: {exc}")
        return _extract_image_text_with_local_fallback(
            image_bytes,
            mime_type,
            f"Screenshot analysis failed: {exc}",
        )

    extracted = (response.text or "").strip()
    if not extracted:
        return _extract_image_text_with_local_fallback(
            image_bytes,
            mime_type,
            "Gemini did not extract readable text from the screenshot.",
        )
    _clear_runtime_error("gemini")
    return extracted


def _extract_json(text: str) -> str:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        parts = cleaned.split("```")
        for part in parts:
            part = part.strip()
            if part.startswith("json"):
                return part[4:].strip()
            if part.startswith("{"):
                return part
    return cleaned


def _score_map(issue_signature: str) -> dict[str, dict[str, Any]]:
    remembered = {}
    for row in top_actions(issue_signature, limit=8):
        action_id = row["action"].get("id") if isinstance(row.get("action"), dict) else None
        remembered[action_id or row["action_id"]] = row
    return remembered


def _rank_actions(issue_signature: str, action_specs: list[Any]) -> list[dict[str, Any]]:
    remembered = _score_map(issue_signature)
    actions: list[dict[str, Any]] = []
    seen: set[str] = set()
    sort_index = 0

    for spec in action_specs:
        try:
            if isinstance(spec, str):
                action = public_action(spec)
            elif isinstance(spec, dict):
                action_id = str(spec.get("id", "")).strip()
                action = public_action(action_id, spec.get("params", {})) if action_id else None
            else:
                action = None
        except ValueError:
            action = None

        if not action:
            continue

        dedupe_key = json.dumps({"id": action["id"], "params": action.get("params", {})}, ensure_ascii=True, sort_keys=True)
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)

        memory = remembered.get(action["id"], {})
        action["score"] = memory.get("score", 0.5)
        action["success_count"] = memory.get("success_count", 0)
        action["failure_count"] = memory.get("failure_count", 0)
        action["_sort_index"] = sort_index
        sort_index += 1
        actions.append(action)

    actions.sort(key=lambda item: (-float(item.get("score", 0.5)), item.get("requires_admin", False), int(item.get("_sort_index", 0)), item["label"].lower()))
    for action in actions:
        action.pop("_sort_index", None)
    return actions


def _scored_action(issue_signature: str, action_id: str, params: dict[str, Any] | None = None) -> dict[str, Any] | None:
    ranked = _rank_actions(issue_signature, [{"id": action_id, "params": params or {}}])
    return ranked[0] if ranked else None


def _assistant_response_hash(text: str) -> str:
    payload = (text or "").strip().lower().encode("utf-8", "ignore")
    return hashlib.sha256(payload).hexdigest()


def _action_memory_key(action: dict[str, Any]) -> str:
    return json.dumps({"id": action.get("id"), "params": action.get("params", {})}, ensure_ascii=True, sort_keys=True)


def _normalize_blocked_action_keys(raw_keys: set[str]) -> set[str]:
    normalized: set[str] = set()
    for item in raw_keys:
        try:
            parsed = json.loads(item)
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(parsed, dict):
            normalized.add(json.dumps(parsed, ensure_ascii=True, sort_keys=True))
    return normalized


def _default_actions_for_signature(issue_signature: str) -> list[Any]:
    if issue_signature in {"assistant_overview", "general_support"}:
        return []

    profile = get_issue_profile(issue_signature)
    action_specs: list[Any] = list(profile.get("action_ids", []))
    remembered = top_actions(issue_signature, limit=4)
    for row in remembered:
        action = row.get("action")
        if isinstance(action, dict):
            action_specs.insert(0, {"id": action.get("id"), "params": action.get("params", {})})
    return action_specs


def _system_snapshot(*, allow_refresh: bool = True) -> dict[str, Any] | None:
    global _SYSTEM_SNAPSHOT_CACHE, _SYSTEM_SNAPSHOT_CACHE_AT

    now = time.monotonic()
    if _SYSTEM_SNAPSHOT_CACHE is not None and now - _SYSTEM_SNAPSHOT_CACHE_AT < SYSTEM_SNAPSHOT_TTL_SECONDS:
        return dict(_SYSTEM_SNAPSHOT_CACHE)
    if not allow_refresh:
        return dict(_SYSTEM_SNAPSHOT_CACHE) if _SYSTEM_SNAPSHOT_CACHE is not None else None

    info = build_system_info(0)
    missing_runtime = [item["name"] for item in info.get("runtime", []) if item.get("status") == "missing"]
    snapshot = {
        "os": info.get("os", {}).get("name", "Windows"),
        "cpu_percent": info.get("cpu", {}).get("usage_percent", 0),
        "memory_percent": info.get("memory", {}).get("percent", 0),
        "missing_runtime": missing_runtime[:4],
    }
    _SYSTEM_SNAPSHOT_CACHE = snapshot
    _SYSTEM_SNAPSHOT_CACHE_AT = now
    return dict(snapshot)


def _seed_actions(issue_signature: str, actions: list[dict[str, Any]]) -> None:
    for action in actions:
        seed_action(issue_signature, action)


def _should_auto_run(result: dict[str, Any]) -> bool:
    if result.get("force_manual"):
        return False
    actions = result.get("actions", [])
    if result.get("issue_signature") not in {"desktop_controls", "automation_schedule", "developer_builder", "self_improvement"}:
        return False
    if len(actions) != 1:
        return False

    action = actions[0]
    return (
        action.get("kind") in AUTO_RUN_KINDS
        and action.get("risk") in AUTO_RUN_RISKS
        and not action.get("requires_admin", False)
    )


def _is_simple_greeting(message: str) -> bool:
    return bool(GREETING_PATTERN.match((message or "").strip()))


def _greeting_response() -> dict[str, Any]:
    return {
        "response": (
            "Hello! I am Ctrl + You. We can chat normally here, and if you want a Windows fix, desktop command, or media task, I can switch into action mode."
        ),
        "issue_signature": "assistant_overview",
        "actions": [],
        "manual_steps": [
            "Examples: 'camera not working', 'set volume to 50%', 'mss32.dll missing in gta', or 'play Chanel on Apple Music'."
        ],
        "provider": "local-direct",
        "auto_run": False,
    }


def _normalize_chat_lookup_text(value: Any) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    text = re.sub(r"[^a-z0-9+]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _normalize_chat_typos(value: Any) -> str:
    normalized = _normalize_chat_lookup_text(value)
    if not normalized:
        return ""

    replacements = {
        "pprice": "price",
        "prcie": "price",
        "prce": "price",
        "prise": "price",
        "ruppes": "rupees",
        "rupess": "rupees",
        "ruppees": "rupees",
        "ruppe": "rupee",
    }
    vocabulary = ("price", "rupees", "rupee", "cost")
    corrected_tokens: list[str] = []
    for token in normalized.split():
        replacement = replacements.get(token)
        if replacement is None:
            suggestion = difflib.get_close_matches(token, vocabulary, n=1, cutoff=0.8)
            replacement = suggestion[0] if suggestion else token
        corrected_tokens.append(replacement)
    return " ".join(corrected_tokens)


def _extract_definition_topic(message: str) -> str:
    text = str(message or "").strip()
    if not text:
        return ""

    match = DEFINITION_LEAD_PATTERN.match(text)
    if match:
        return _normalize_chat_lookup_text(match.group("topic"))

    if QUESTION_PATTERN.search(text) and len(text.split()) <= 6:
        return _normalize_chat_lookup_text(text.rstrip("?.!"))

    return ""


def _extract_embedded_command_task(message: str) -> str:
    text = str(message or "").strip()
    if not text or not _wants_exact_command(text):
        return ""
    lowered = text.lower()

    delimiters = (
        " command to ",
        " command for ",
        " script to ",
        " script for ",
        " powershell to ",
        " powershell for ",
        " cmd to ",
        " cmd for ",
        " winget to ",
        " winget for ",
        " choco to ",
        " choco for ",
        " chocolatey to ",
        " chocolatey for ",
    )
    for delimiter in delimiters:
        index = lowered.find(delimiter)
        if index < 0:
            continue
        task = text[index + len(delimiter):].strip(" .!?\"'")
        if task:
            return task
    return ""


def _match_local_chat_topic(message: str) -> dict[str, Any] | None:
    topic_text = _extract_definition_topic(message)
    if not topic_text:
        return None

    alias_lookup: dict[str, dict[str, Any]] = {}
    aliases: list[str] = []
    for topic in LOCAL_CHAT_TOPICS.values():
        for alias in topic.get("aliases", ()):
            normalized = _normalize_chat_lookup_text(alias)
            if normalized:
                alias_lookup[normalized] = topic
                aliases.append(normalized)

    if topic_text in alias_lookup:
        return dict(alias_lookup[topic_text])

    match = difflib.get_close_matches(topic_text, aliases, n=1, cutoff=0.74)
    if match:
        return dict(alias_lookup[match[0]])
    return None


def _split_manual_fix_steps(text: str, limit: int = 4) -> list[str]:
    candidates: list[str] = []
    for line in re.split(r"(?:\r?\n)+", str(text or "")):
        cleaned = re.sub(r"^\s*\d+\.\s*", "", line).strip()
        cleaned = cleaned.strip("- ").strip()
        if cleaned:
            candidates.append(cleaned)

    if not candidates:
        for sentence in re.split(r"(?<=[.!?])\s+", str(text or "").strip()):
            cleaned = sentence.strip()
            if cleaned:
                candidates.append(cleaned)

    deduped: list[str] = []
    seen: set[str] = set()
    for item in candidates:
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= limit:
            break
    return deduped


def _resource_action_specs(resources: list[dict[str, str]], limit: int = 4) -> list[dict[str, Any]]:
    ordered = sorted(
        [resource for resource in resources if resource.get("url")],
        key=lambda item: (0 if item.get("kind") == "official" else 1, item.get("label", "").lower()),
    )
    specs: list[dict[str, Any]] = []
    seen: set[str] = set()
    for resource in ordered:
        url = str(resource.get("url", "")).strip()
        if not url or url in seen:
            continue
        seen.add(url)
        label = str(resource.get("label", "")).strip() or "Open resource"
        kind = str(resource.get("kind", "")).strip().lower()
        if kind == "official":
            summary = "Open the official support or download page in the default browser."
        elif kind == "manual":
            summary = "Open the manual reference page in the default browser."
        else:
            summary = "Open the linked resource in the default browser."
        specs.append(
            {
                "id": "web.open_url",
                "params": {
                    "url": url,
                    "label": label,
                    "summary": summary,
                },
            }
        )
        if len(specs) >= limit:
            break
    return specs


def _summarize_resource_priority(resources: list[dict[str, str]]) -> str:
    if not resources:
        return ""
    has_official = any(str(item.get("kind", "")).lower() == "official" for item in resources)
    has_manual = any(str(item.get("kind", "")).lower() == "manual" for item in resources)
    if has_official and has_manual:
        return "I put official vendor or Microsoft sources first and kept manual references as the last resort."
    if has_official:
        return "I put the official vendor or Microsoft sources first."
    return "I only found manual references for this case."


def _local_acknowledgement_response(message: str) -> dict[str, Any] | None:
    normalized = _normalize_chat_lookup_text(message)
    if not normalized or not ACKNOWLEDGEMENT_PATTERN.match(message or ""):
        return None

    if "normal chat thread" in normalized:
        response = (
            "Done. I will keep this as a normal chat thread, answer questions directly, and only switch into fix or command mode when the message clearly asks for it."
        )
    else:
        response = "Done. We can keep going naturally from here."

    return {
        "response": response,
        "issue_signature": "general_support",
        "actions": [],
        "manual_steps": [
            "You can ask about something from a few messages ago and I will use the current thread as context when it is relevant.",
            "If you switch to a Windows issue or desktop command, I will move into the safest action or fix path automatically.",
        ],
        "provider": "local-chat",
        "auto_run": False,
    }


def _local_topic_response(message: str) -> dict[str, Any] | None:
    topic = _match_local_chat_topic(message)
    if not topic:
        return None

    return {
        "response": str(topic.get("response", "")).strip(),
        "issue_signature": "general_support",
        "actions": [],
        "manual_steps": [step for step in topic.get("manual_steps", []) if isinstance(step, str)][:4],
        "provider": "local-chat",
        "auto_run": False,
    }


def _assistant_architecture_response(message: str) -> dict[str, Any] | None:
    normalized = _normalize_chat_lookup_text(message)
    if not normalized or not ASSISTANT_ARCHITECTURE_PATTERN.search(normalized):
        return None
    if not (
        QUESTION_PATTERN.search(message or "")
        or any(token in normalized for token in ("hard", "maintain", "build", "assistant", "routine", "routines"))
    ):
        return None

    response = (
        "A desktop assistant like Alexa, Google Assistant, or Siri is maintainable if we keep it layered: normal conversation, "
        "intent routing, safe local actions, memory, and optional routines. The hard part is not chat itself, it is keeping automation safe and predictable."
    )
    manual_steps = [
        "Priority 1 should stay local and deterministic: commands, Windows fixes, and approved actions should run without waiting on a cloud model.",
        "Priority 2 is official-source help: vendor downloads, Microsoft runtimes, and exact commands should come before any third-party workaround.",
        "Priority 3 is high-risk browser automation. Selenium-style clicking can be added later, but it should stay opt-in because it is less reliable than direct commands or official links.",
    ]

    return {
        "response": response,
        "issue_signature": "general_support",
        "actions": [],
        "manual_steps": manual_steps,
        "provider": "local-chat",
        "auto_run": False,
    }


def _chat_mode_complaint_response(message: str) -> dict[str, Any] | None:
    normalized = _normalize_chat_lookup_text(message)
    if not normalized or not CHAT_MODE_COMPLAINT_PATTERN.search(normalized):
        return None

    return {
        "response": (
            "You are right. I should answer directly instead of repeating that I can chat. From here, I will treat this as a normal conversation unless you clearly ask for a Windows fix or a desktop action."
        ),
        "issue_signature": "general_support",
        "actions": [],
        "manual_steps": [
            "Ask the next question naturally and I will answer it directly.",
            "If you switch to something like 'open this PC' or 'fix camera not working', I will move into action mode automatically.",
        ],
        "provider": "local-chat",
        "auto_run": False,
    }


def _environment_variable_response(message: str) -> dict[str, Any] | None:
    normalized = _normalize_chat_lookup_text(message)
    if not normalized or not ENVIRONMENT_VARIABLE_PATTERN.search(normalized):
        return None
    if not any(token in normalized for token in ("add", "new", "create", "edit", "change", "open", "set", "update")):
        return None

    action = _scored_action("desktop_controls", "app.open_known", {"app": "environment variables"})
    if action is None:
        return None

    response = "I can open Environment Variables so you can add or edit one on this PC."
    if any(token in normalized for token in ("add", "new", "create")):
        response = "I can open Environment Variables so you can add a new variable on this PC."

    return {
        "response": response,
        "issue_signature": "desktop_controls",
        "actions": [action],
        "manual_steps": [
            "Use 'User variables' for just your account, or 'System variables' for all users.",
            "Choose New or Edit, save the change, and then reopen any terminal or app that should see the updated variable.",
        ],
        "provider": "local-direct",
        "auto_run": False,
    }


def _small_talk_response(message: str) -> dict[str, Any] | None:
    if not SMALL_TALK_PATTERN.match(str(message or "").strip()):
        return None

    normalized = _normalize_chat_lookup_text(message)
    if "thank" in normalized or normalized == "thx":
        response = "You're welcome."
    else:
        response = "Nice. What do you want to do next?"

    return {
        "response": response,
        "issue_signature": "general_support",
        "actions": [],
        "manual_steps": [],
        "provider": "local-chat",
        "auto_run": False,
    }


def _extract_price_query(message: str) -> str:
    text = _normalize_chat_typos(message)
    if not text:
        return ""

    for pattern in PRICE_QUERY_PATTERNS:
        match = pattern.match(text)
        if not match:
            continue
        query = str(match.group("query") or "").strip(" .!?\"'")
        if query:
            return query
    return ""


def _price_query_response(message: str) -> dict[str, Any] | None:
    query = _extract_price_query(message)
    if not query:
        return None

    search_query = f"{query} price"
    search_url = f"https://www.google.com/search?q={urllib.parse.quote_plus(search_query)}"
    action = _scored_action(
        "general_support",
        "web.open_url",
        {
            "url": search_url,
            "label": f"Search {query} price",
            "summary": "Open a live web search for the current price in the default browser.",
        },
    )
    if action is None:
        return None

    return {
        "response": f"I cannot verify live prices locally, but I can open a live search for {query} right away.",
        "issue_signature": "general_support",
        "actions": [action],
        "manual_steps": [
            "Check the official brand store first, then compare one or two trusted marketplaces for the current price.",
        ],
        "provider": "local-chat",
        "auto_run": False,
    }


def _web_search_action_response(query: str, *, response_text: str, provider: str = "online_db") -> dict[str, Any] | None:
    cleaned_query = str(query or "").strip()
    if not cleaned_query:
        return None
    search_url = f"https://www.google.com/search?q={urllib.parse.quote_plus(cleaned_query)}"
    action = _scored_action(
        "general_support",
        "web.open_url",
        {
            "url": search_url,
            "label": f"Search {cleaned_query}",
            "summary": "Open a live web search in the default browser.",
        },
    )
    if action is None:
        return None
    return {
        "response": response_text,
        "issue_signature": "general_support",
        "actions": [action],
        "manual_steps": [
            "This free online-db path opens live search instead of spending paid model tokens when direct local knowledge is not enough.",
        ],
        "provider": provider,
        "auto_run": False,
    }


def _extract_duckduckgo_answer(payload: dict[str, Any]) -> dict[str, str] | None:
    answer = str(payload.get("Answer") or "").strip()
    if answer:
        return {
            "answer": answer,
            "source_url": str(payload.get("AnswerURL") or "").strip(),
            "source_label": str(payload.get("Heading") or "DuckDuckGo answer").strip() or "DuckDuckGo answer",
        }

    abstract = str(payload.get("AbstractText") or "").strip()
    if abstract:
        return {
            "answer": abstract,
            "source_url": str(payload.get("AbstractURL") or "").strip(),
            "source_label": str(payload.get("Heading") or "DuckDuckGo topic").strip() or "DuckDuckGo topic",
        }

    definition = str(payload.get("Definition") or "").strip()
    if definition:
        return {
            "answer": definition,
            "source_url": str(payload.get("DefinitionURL") or "").strip(),
            "source_label": str(payload.get("Heading") or "DuckDuckGo definition").strip() or "DuckDuckGo definition",
        }

    related = payload.get("RelatedTopics")
    if isinstance(related, list):
        for item in related:
            if not isinstance(item, dict):
                continue
            text = str(item.get("Text") or "").strip()
            first_url = str(item.get("FirstURL") or "").strip()
            if text:
                return {
                    "answer": text,
                    "source_url": first_url,
                    "source_label": str(item.get("Name") or "DuckDuckGo related topic").strip() or "DuckDuckGo related topic",
                }
            topics = item.get("Topics")
            if isinstance(topics, list):
                for nested in topics:
                    if not isinstance(nested, dict):
                        continue
                    nested_text = str(nested.get("Text") or "").strip()
                    nested_url = str(nested.get("FirstURL") or "").strip()
                    if nested_text:
                        return {
                            "answer": nested_text,
                            "source_url": nested_url,
                            "source_label": str(item.get("Name") or "DuckDuckGo related topic").strip() or "DuckDuckGo related topic",
                        }
    return None


def _online_db_answer(message: str) -> dict[str, str] | None:
    query = str(message or "").strip()
    if not query:
        return None

    candidates = [query]
    stripped_query = _strip_search_lead(query)
    if stripped_query and stripped_query.lower() != query.lower():
        candidates.append(stripped_query)
    definition_match = DEFINITION_LEAD_PATTERN.match(query)
    if definition_match:
        topic = str(definition_match.group("topic") or "").strip(" .!?")
        if topic and topic.lower() != query.lower():
            candidates.append(topic)

    for candidate_query in candidates:
        url = "https://api.duckduckgo.com/?" + urllib.parse.urlencode(
            {
                "q": candidate_query,
                "format": "json",
                "no_redirect": "1",
                "no_html": "1",
                "skip_disambig": "0",
            }
        )
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "CTRL-YOU/1.0",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=ONLINE_DB_TIMEOUT_SECONDS) as response:
                payload = json.loads(response.read().decode("utf-8", errors="ignore"))
        except Exception:
            continue

        if not isinstance(payload, dict):
            continue

        answer = _extract_duckduckgo_answer(payload)
        if answer:
            return answer

    return None


def _strip_search_lead(text: str) -> str:
    current = str(text or "").strip()
    for _ in range(3):
        match = SEARCH_LEAD_PATTERN.match(current)
        if not match:
            break
        next_value = str(match.group("topic") or "").strip(" .!?")
        if not next_value or next_value.lower() == current.lower():
            break
        current = next_value
    return current


def _looks_like_online_lookup_request(message: str) -> bool:
    text = str(message or "").strip()
    if not text:
        return False
    if QUESTION_PATTERN.search(text):
        return True
    return bool(SEARCH_LEAD_PATTERN.match(text))


def _online_db_response(message: str, issue_signature: str, context: str) -> dict[str, Any] | None:
    if issue_signature not in {"general_support", "assistant_overview"}:
        return None

    price_query = _extract_price_query(message)
    if price_query:
        result = _price_query_response(message)
        if result is not None:
            result["provider"] = "online_db"
        return result

    normalized = _normalize_chat_lookup_text(message)
    if not normalized or not _looks_like_online_lookup_request(message):
        return None

    search_query = _strip_search_lead(message) or str(message or "").strip()
    answer = _online_db_answer(message)
    if answer:
        actions: list[dict[str, Any]] = []
        source_url = str(answer.get("source_url") or "").strip()
        if source_url:
            action = _scored_action(
                "general_support",
                "web.open_url",
                {
                    "url": source_url,
                    "label": f"Open source: {answer.get('source_label') or 'online source'}",
                    "summary": "Open the free online source used for this answer.",
                },
            )
            if action is not None:
                actions = [action]
        return {
            "response": str(answer.get("answer") or "").strip(),
            "issue_signature": "general_support",
            "actions": actions,
            "manual_steps": [
                "This answer came from the free online-db/search path before any paid model was considered.",
            ],
            "provider": "online_db",
            "auto_run": False,
        }

    if _looks_like_follow_up(message) and str(context or "").strip():
        return _web_search_action_response(
            _strip_search_lead(f"{context} {message}") or f"{context} {message}",
            response_text="I could not get a confident free online-db answer for that follow-up, but I can open a live search for it now.",
            provider="online_db",
        )

    return _web_search_action_response(
        search_query,
        response_text="I could not answer that confidently from the free online-db source alone, but I can open a live web search instead of spending paid model tokens.",
        provider="online_db",
    )


def _diagnostic_issue_response(message: str, issue_signature: str) -> dict[str, Any] | None:
    normalized = _normalize_chat_lookup_text(message)
    if issue_signature not in {"dll_runtime_missing", "driver_device", "windows_repair", "storage_cleanup", "configuration_path"}:
        return None
    if not SPECIFIC_ISSUE_PATTERN.search(normalized):
        return None

    try:
        analysis = analyze_error_text(message)
    except Exception:
        return None

    resource_specs = _resource_action_specs(list(analysis.get("resources", [])))
    ranked_actions = _rank_actions(
        issue_signature,
        resource_specs + _default_actions_for_signature(issue_signature),
    )

    explanation = str(analysis.get("explanation", "")).strip()
    resource_note = _summarize_resource_priority(list(analysis.get("resources", [])))
    response = explanation or "I analyzed the issue and pulled together the safest next steps I can offer here."
    if resource_note:
        response = f"{response} {resource_note}"

    manual_steps = _split_manual_fix_steps(str(analysis.get("fix", "")))
    if not manual_steps:
        manual_steps = [str(cause).strip() for cause in analysis.get("causes", []) if str(cause).strip()][:3]

    return {
        "response": response,
        "issue_signature": issue_signature,
        "actions": ranked_actions,
        "manual_steps": manual_steps[:4],
        "provider": "local-analysis",
        "auto_run": False,
    }


def _local_general_chat_response(message: str, context: str) -> dict[str, Any] | None:
    acknowledgement = _local_acknowledgement_response(message)
    if acknowledgement is not None:
        return acknowledgement

    topic = _local_topic_response(message)
    if topic is not None:
        return topic

    architecture = _assistant_architecture_response(message)
    if architecture is not None:
        return architecture

    complaint = _chat_mode_complaint_response(message)
    if complaint is not None:
        return complaint

    small_talk = _small_talk_response(message)
    if small_talk is not None:
        return small_talk

    price_query = _price_query_response(message)
    if price_query is not None:
        return price_query

    normalized = _normalize_chat_lookup_text(message)
    if not normalized or not QUESTION_PATTERN.search(message or ""):
        return None

    follow_up = _looks_like_follow_up(message) and bool(str(context or "").strip())
    manual_steps = [
        "If this becomes a Windows issue or a desktop command, I will switch into local fix or action mode automatically.",
        "If you want the exact PowerShell, cmd, winget, or choco command for something, ask for the exact command and I will surface it when I can.",
    ]
    if follow_up:
        manual_steps.insert(0, "I can see earlier thread context here, so you can keep asking follow-up questions without restating everything.")

    return {
        "response": (
            "I can stay in normal chat mode here too, but for broad open-ended knowledge I am still strongest when a cloud model is online. "
            "Locally, I can already handle Windows help, desktop commands, app behavior, and a growing set of AI and NLP basics."
        ),
        "issue_signature": "general_support",
        "actions": [],
        "manual_steps": manual_steps[:4],
        "provider": "local-chat",
        "auto_run": False,
    }


def _embedded_command_response(message: str, context: str) -> dict[str, Any] | None:
    task = _extract_embedded_command_task(message)
    if not task:
        return None

    direct = _direct_desktop_response(task)
    if direct is not None:
        response = str(direct.get("response", "")).strip()
        if response:
            direct["response"] = f"{response} Since you asked for the exact command, I kept it in manual mode."
        return direct

    task_signature = _resolve_issue_signature(task, context)
    diagnostic = _diagnostic_issue_response(task, task_signature)
    if diagnostic is not None:
        response = str(diagnostic.get("response", "")).strip()
        if response:
            diagnostic["response"] = f"{response} Since you asked for the exact command or target, I included it below."
        return diagnostic

    return None


def _normalize_leading_verb(message: str, allowed: set[str]) -> str:
    text = str(message or "")
    match = re.match(r"^\s*(?P<verb>[a-z]+)", text, re.IGNORECASE)
    if not match:
        return text

    verb = match.group("verb").lower()
    if verb in allowed:
        return text

    suggestion = difflib.get_close_matches(verb, sorted(allowed), n=1, cutoff=0.74)
    if not suggestion:
        return text

    start, end = match.span("verb")
    return f"{text[:start]}{suggestion[0]}{text[end:]}"


def _media_play_response(message: str) -> dict[str, Any] | None:
    normalized_message = _normalize_leading_verb(message, {"play", "watch", "listen", "open"})
    match = MEDIA_PLAY_PATTERN.search((normalized_message or "").strip())
    if not match:
        return None

    query = match.group("query").strip(" .!?\"'")
    platform_input = match.group("platform").strip()
    platform = normalize_media_platform(platform_input)
    if not platform or not query:
        return None

    action = _scored_action("desktop_controls", "media.open_platform_search", {"platform": platform, "query": query})
    assert action is not None
    platform_label = action["label"].replace("Play on ", "")
    if platform == "youtube":
        response = (
            f"I can open the top YouTube match for '{query}' and ask the browser to autoplay it."
        )
        manual_steps = [
            "This opens a concrete YouTube watch link instead of the generic search page.",
            "Autoplay still depends on your browser policy and YouTube restrictions.",
        ]
    elif platform == "spotify":
        response = (
            f"I can send '{query}' straight to the installed Spotify app instead of opening Edge."
        )
        manual_steps = [
            "This targets the Spotify app on this PC.",
            "Spotify decides whether it lands on search results or starts playback based on the signed-in app session.",
        ]
    elif platform == "apple_music":
        response = (
            f"I can open Apple Music on the closest matching track I find for '{query}'."
        )
        manual_steps = [
            "This targets the Apple Music app handler instead of a generic browser search.",
            "Actual playback still depends on Apple Music sign-in and catalog availability.",
        ]
    else:
        response = (
            f"I can open {platform_label} with results for '{query}'. "
            "If you are already signed in there, you can start playback from that page."
        )
        manual_steps = [
            "This opens the platform search page in your default browser.",
            "Some services still need one extra click before audio or video starts.",
        ]
    return {
        "response": response,
        "issue_signature": "desktop_controls",
        "actions": [action],
        "manual_steps": manual_steps,
        "provider": "local-direct",
        "auto_run": False,
    }


def _media_transport_response(message: str) -> dict[str, Any] | None:
    command = normalize_media_transport(message)
    if not command:
        return None

    action = _scored_action("desktop_controls", "media.transport", {"command": command})
    assert action is not None

    if command in {"pause", "play"}:
        response = (
            f"I can send the system {action['label'].lower()} key right away, just like a headset button or touchpad media gesture."
        )
        manual_steps = [
            "Windows forwards this to the player that currently owns media playback.",
        ]
    else:
        response = (
            f"I can send the system {action['label'].lower()} key right away, just like media keys on earbuds, keyboards, or touchpads."
        )
        manual_steps = [
            "Windows forwards this to the active media session on the PC.",
        ]

    return {
        "response": response,
        "issue_signature": "desktop_controls",
        "actions": [action],
        "manual_steps": manual_steps,
        "provider": "local-direct",
        "auto_run": False,
    }


def _extract_open_request_target(message: str) -> str | None:
    match = OPEN_REQUEST_PATTERN.match((message or "").strip())
    if not match:
        return None

    target = match.group("target").strip(" .!?\"'")
    target = re.sub(r"\b(?:please|for me)\b\s*$", "", target, flags=re.IGNORECASE).strip()
    target = re.sub(r"^(?:the|my)\s+", "", target, flags=re.IGNORECASE).strip()
    return target or None


def _unsupported_open_response(target: str) -> dict[str, Any]:
    return {
        "response": f"I recognized this as an open request, but I do not have a safe local action for '{target}' yet. I will not show unrelated repair steps for it.",
        "issue_signature": "desktop_controls",
        "actions": [],
        "manual_steps": [
            "Try a supported target like This PC, notepad, explorer, settings, display settings, sound settings, environment variables, camera, paint, photos, cmd, Spotify, Netflix, Prime Video, YouTube, Apple Music, Amazon, Google Drive, or Xbox.",
        ],
        "provider": "local-direct",
        "auto_run": False,
    }


def _extract_website_search_query(target: str) -> str | None:
    text = str(target or "").strip(" .!?\"'")
    if not text:
        return None

    patterns = (
        re.compile(r"^(?P<query>.+?)\s+(?:official\s+)?website$", re.IGNORECASE),
        re.compile(r"^(?P<query>.+?)\s+(?:official\s+)?site$", re.IGNORECASE),
        re.compile(r"^(?:website|site)\s+(?:for|of)\s+(?P<query>.+)$", re.IGNORECASE),
        re.compile(r"^(?:official\s+)?website\s+(?P<query>.+)$", re.IGNORECASE),
    )
    for pattern in patterns:
        match = pattern.match(text)
        if not match:
            continue
        query = match.group("query").strip(" .!?\"'")
        if query:
            return query
    return None


def _normalize_toggle_target(value: str) -> str | None:
    target = str(value or "").strip().lower()
    if not target:
        return None
    target = re.sub(r"[.!?\"']", "", target)
    target = re.sub(r"\b(?:the|my|pc|computer)\b", "", target, flags=re.IGNORECASE)
    target = re.sub(r"\s+", " ", target).strip()
    return TOGGLE_TARGET_ALIASES.get(target)


def _extract_toggle_request(message: str) -> tuple[str, bool] | None:
    text = (message or "").strip()
    for pattern in TOGGLE_REQUEST_PATTERNS:
        match = pattern.match(text)
        if not match:
            continue

        target = _normalize_toggle_target(match.groupdict().get("target", ""))
        if not target:
            continue

        state = match.groupdict().get("state")
        if state:
            return target, state.lower() == "on"

        verb = (match.groupdict().get("verb") or "").lower()
        if verb == "enable":
            return target, True
        if verb == "disable":
            return target, False

    return None


def _toggle_manual_steps(action_id: str, enabled: bool) -> list[str]:
    if action_id == "wireless.set_bluetooth":
        if enabled:
            return [
                "This may reconnect Bluetooth headphones, keyboards, mice, or controllers.",
                "If Bluetooth stays unavailable, check the Bluetooth settings page that opens after the action runs.",
            ]
        return [
            "This may disconnect Bluetooth headphones, keyboards, mice, or controllers immediately.",
            "Turn Bluetooth back on with the same command whenever you want those devices to reconnect.",
        ]

    if action_id == "network.set_wifi":
        if enabled:
            return [
                "If you are still offline afterward, reconnect to the preferred wireless network from the Wi-Fi settings page.",
            ]
        return [
            "This disconnects the PC from Wi-Fi until you turn it back on again.",
        ]

    return []


def _seconds_from_duration(amount_text: str, unit_text: str) -> int | None:
    try:
        amount = int(str(amount_text or "").strip())
    except (TypeError, ValueError):
        return None
    unit = str(unit_text or "").strip().lower()
    if amount <= 0:
        return None
    if unit.startswith("hour") or unit.startswith("hr"):
        return amount * 3600
    if unit.startswith("minute") or unit.startswith("min"):
        return amount * 60
    return amount


def _format_duration_text(seconds: int) -> str:
    total_seconds = max(1, int(seconds))
    if total_seconds >= 3600 and total_seconds % 3600 == 0:
        hours = total_seconds // 3600
        return f"{hours} hour{'s' if hours != 1 else ''}"
    if total_seconds >= 60 and total_seconds % 60 == 0:
        minutes = total_seconds // 60
        return f"{minutes} minute{'s' if minutes != 1 else ''}"
    return f"{total_seconds} second{'s' if total_seconds != 1 else ''}"


def _parse_local_time(value: str) -> tuple[str, datetime] | None:
    text = str(value or "").strip().lower()
    if not text:
        return None
    now = datetime.now().astimezone()
    for fmt in ("%I:%M %p", "%I %p", "%H:%M"):
        try:
            parsed = datetime.strptime(text.upper(), fmt)
            target = now.replace(hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0)
            return target.strftime("%H:%M"), target
        except ValueError:
            continue
    return None


def _parse_relative_alarm_request(message: str) -> dict[str, Any] | None:
    now = datetime.now().astimezone()
    for pattern in RELATIVE_ALARM_REQUEST_PATTERNS:
        match = pattern.match((message or "").strip())
        if not match:
            continue
        seconds = _seconds_from_duration(match.group("amount"), match.group("unit"))
        if not seconds:
            continue
        target = now + timedelta(seconds=seconds)
        label = str(match.groupdict().get("label") or "").strip(" .!?\"'") or "Alarm"
        return {
            "time_iso": target.isoformat(),
            "label": label,
            "display_time": target.strftime("%I:%M:%S %p").lstrip("0"),
            "relative_text": _format_duration_text(seconds),
        }
    return None


def _normalize_schedule_kind_and_days(value: str) -> tuple[str, list[str]]:
    text = str(value or "").strip().lower()
    if text in {"every day", "daily"}:
        return "daily", []
    if text in {"every weekday", "weekdays"}:
        return "weekly", ["MON", "TUE", "WED", "THU", "FRI"]
    mapping = {
        "every monday": ["MON"],
        "every tuesday": ["TUE"],
        "every wednesday": ["WED"],
        "every thursday": ["THU"],
        "every friday": ["FRI"],
        "every saturday": ["SAT"],
        "every sunday": ["SUN"],
    }
    if text in mapping:
        return "weekly", mapping[text]
    return "daily", []


def _parse_timer_request(message: str) -> dict[str, Any] | None:
    for pattern in TIMER_REQUEST_PATTERNS:
        match = pattern.match((message or "").strip())
        if not match:
            continue
        seconds = _seconds_from_duration(match.group("amount"), match.group("unit"))
        if not seconds:
            continue
        label = str(match.groupdict().get("label") or "").strip(" .!?\"'")
        return {"seconds": seconds, "label": label}
    return None


def _parse_alarm_request(message: str) -> dict[str, Any] | None:
    relative_alarm = _parse_relative_alarm_request(message)
    if relative_alarm is not None:
        return relative_alarm

    for pattern in ALARM_REQUEST_PATTERNS:
        match = pattern.match((message or "").strip())
        if not match:
            continue
        parsed_time = _parse_local_time(match.group("time"))
        if not parsed_time:
            continue
        _time_hhmm, target = parsed_time
        day = str(match.groupdict().get("day") or "").strip().lower()
        now = datetime.now().astimezone()
        if day == "tomorrow":
            target = target + timedelta(days=1)
        elif target <= now:
            target = target + timedelta(days=1)
        label = str(match.groupdict().get("label") or "").strip(" .!?\"'") or "Alarm"
        return {"time_iso": target.isoformat(), "label": label, "display_time": target.strftime("%I:%M %p")}
    return None


def _current_time_response(message: str) -> dict[str, Any] | None:
    if not CURRENT_TIME_PATTERN.match((message or "").strip()):
        return None

    now = datetime.now().astimezone()
    time_text = now.strftime("%I:%M:%S %p").lstrip("0")
    date_text = now.strftime("%A, %d %b %Y")
    timezone_text = now.tzname() or "local time"
    return {
        "response": f"It is {time_text} on {date_text} ({timezone_text}).",
        "issue_signature": "general_support",
        "actions": [],
        "manual_steps": [],
        "provider": "local-time",
        "auto_run": False,
    }


def _parse_self_improvement_request(message: str) -> dict[str, str] | None:
    text = (message or "").strip()
    if not text:
        return None

    if SELF_IMPROVEMENT_LIST_PATTERN.match(text):
        return {"mode": "list"}

    remove_match = SELF_IMPROVEMENT_REMOVE_PATTERN.match(text)
    if remove_match:
        query = str(remove_match.group("query") or "").strip(" .!?\"'")
        if query:
            return {"mode": "remove", "query": query}

    for pattern in SELF_IMPROVEMENT_STATUS_PATTERNS:
        status_match = pattern.match(text)
        if not status_match:
            continue
        query = str(status_match.group("query") or "").strip(" .!?\"'")
        status = str(status_match.group("status") or "").strip().lower()
        if query and status:
            return {"mode": "status", "query": query, "status": status}

    for pattern in SELF_IMPROVEMENT_CREATE_PATTERNS:
        create_match = pattern.match(text)
        if not create_match:
            continue
        instruction = str(create_match.group("instruction") or "").strip(" .!?")
        if instruction:
            return {"mode": "create", "instruction": instruction}

    if SELF_IMPROVEMENT_OVERVIEW_PATTERN.search(text):
        return {"mode": "overview"}

    return None


def _local_self_improvement_spec(instruction: str, existing_item: dict[str, Any] | None = None) -> dict[str, Any]:
    cleaned = re.sub(r"\s+", " ", str(instruction or "").strip()).strip(" .!?")
    title_seed = cleaned or "Improve the assistant"
    title_seed = re.sub(r"^(?:to|by|for)\s+", "", title_seed, flags=re.IGNORECASE)
    title = title_seed[:1].upper() + title_seed[1:]
    if len(title) > 72:
        title = title[:69].rstrip() + "..."
    if not title.lower().startswith(("improve", "fix", "reduce", "support", "add", "learn")):
        title = f"Improve {title[:64]}".strip()

    lowered = cleaned.lower()
    tags: list[str] = []
    for token, tag in (
        ("chat", "chat"),
        ("voice", "voice"),
        ("tool", "tools"),
        ("code", "code"),
        ("feedback", "feedback"),
        ("automation", "automation"),
        ("routine", "automation"),
        ("timer", "automation"),
        ("alarm", "automation"),
        ("ui", "ui"),
        ("design", "ui"),
        ("performance", "performance"),
        ("loading", "performance"),
        ("speed", "performance"),
        ("screen", "vision"),
        ("screenshot", "vision"),
    ):
        if token in lowered and tag not in tags:
            tags.append(tag)

    priority = "medium"
    if any(keyword in lowered for keyword in ("every", "all over", "frequently", "always", "critical", "serious")):
        priority = "high"

    suggested_changes = [
        "Turn this request into a tracked backlog item instead of leaving it in chat only.",
        "Use future assistant feedback and failure patterns to reprioritize this upgrade automatically.",
    ]
    if "code" in lowered or "patch" in lowered:
        suggested_changes.insert(0, "Favor capability-building or code-path changes over another canned response.")

    summary = cleaned or "Improve the assistant based on this request."
    if existing_item:
        summary = f"Update the existing improvement item so it now focuses on: {summary}"

    return {
        "title": title,
        "summary": summary,
        "priority": priority,
        "tags": tags[:6],
        "suggested_changes": suggested_changes[:5],
    }


def _self_improvement_prompt(instruction: str, existing_item: dict[str, Any] | None = None) -> str:
    existing_payload = ""
    if existing_item:
        existing_payload = f"\nExisting improvement item to update:\n{json.dumps(existing_item, ensure_ascii=True)}\n"
    return (
        "You design self-improvement backlog items for a Windows desktop assistant.\n"
        "Return strict JSON only.\n"
        "Schema: {\n"
        '  "title": string,\n'
        '  "summary": string,\n'
        '  "priority": "low" | "medium" | "high",\n'
        '  "tags": [string],\n'
        '  "suggested_changes": [string]\n'
        "}\n"
        "Rules:\n"
        "- Write a concise title a human could recognize later.\n"
        "- Summary should describe the improvement clearly, not as a command to the user.\n"
        "- suggested_changes should be 2 to 5 concrete internal upgrade ideas.\n"
        "- Prefer durable capability improvements over one-off wording tweaks.\n"
        f"{existing_payload}"
        f"Instruction: {instruction}"
    )


def _openai_self_improvement_spec(instruction: str, existing_item: dict[str, Any] | None = None) -> dict[str, Any] | None:
    client, _message = _get_openai_client()
    if client is None:
        return None
    try:
        response = client.responses.create(
            model=OPENAI_MODEL,
            input=_self_improvement_prompt(instruction, existing_item),
            text={"format": {"type": "json_object"}},
        )
        raw_text = (getattr(response, "output_text", "") or "").strip()
        payload = json.loads(_extract_json(raw_text))
    except Exception as exc:
        _remember_runtime_error("openai", _friendly_provider_error("openai", exc))
        return None
    _clear_runtime_error("openai")
    return payload if isinstance(payload, dict) else None


def _gemini_self_improvement_spec(instruction: str, existing_item: dict[str, Any] | None = None) -> dict[str, Any] | None:
    client, _message = _get_gemini_client()
    if client is None:
        return None
    try:
        request_kwargs: dict[str, Any] = {
            "model": GEMINI_MODEL,
            "contents": _self_improvement_prompt(instruction, existing_item),
        }
        if genai_types is not None:
            request_kwargs["config"] = genai_types.GenerateContentConfig(response_mime_type="application/json")
        response = client.models.generate_content(**request_kwargs)
        raw_text = (response.text or "").strip()
        payload = json.loads(_extract_json(raw_text))
    except Exception as exc:
        _remember_runtime_error("gemini", _friendly_provider_error("gemini", exc))
        return None
    _clear_runtime_error("gemini")
    return payload if isinstance(payload, dict) else None


def _self_improvement_spec(instruction: str, provider_preference: str, existing_item: dict[str, Any] | None = None) -> tuple[dict[str, Any], str]:
    preferred = _normalize_provider_preference(provider_preference)
    _provider, _status, statuses = _resolve_provider(preferred)
    candidates: list[str] = []
    if preferred in {"openai", "gemini"}:
        candidates = [preferred]
    elif preferred in {"local", "online_db"}:
        return _local_self_improvement_spec(instruction, existing_item), "local"
    else:
        for name in REMOTE_PROVIDER_ORDER:
            if statuses.get(name, {}).get("available"):
                candidates.append(name)

    for name in candidates:
        payload = _openai_self_improvement_spec(instruction, existing_item) if name == "openai" else _gemini_self_improvement_spec(instruction, existing_item)
        if payload and str(payload.get("title") or "").strip() and str(payload.get("summary") or "").strip():
            return payload, name
    return _local_self_improvement_spec(instruction, existing_item), "local"


def _self_improvement_response(message: str, provider_preference: str) -> dict[str, Any] | None:
    request = _parse_self_improvement_request(message)
    if request is None:
        return None

    if request["mode"] == "list":
        action = _scored_action("self_improvement", "improvement.list_items", {})
        assert action is not None
        return {
            "response": "I can show the assistant self-improvement backlog now.",
            "issue_signature": "self_improvement",
            "actions": [action],
            "manual_steps": [
                "These items can come from direct upgrade requests or from bad replies you marked as unhelpful.",
            ],
            "provider": "improvement-local",
            "auto_run": False,
        }

    if request["mode"] == "overview":
        items = list_self_improvements(limit=4)
        action = _scored_action("self_improvement", "improvement.list_items", {})
        assert action is not None
        manual_steps = []
        if items:
            manual_steps.append("Top current items: " + "; ".join(str(item.get("title") or "") for item in items[:3] if str(item.get("title") or "").strip()))
        else:
            manual_steps.append("I do not have a saved self-improvement backlog yet, but I can start one from this request or from your thumbs-down feedback.")
        return {
            "response": "I can keep a real self-improvement backlog for the assistant and use feedback to grow it over time.",
            "issue_signature": "self_improvement",
            "actions": [action],
            "manual_steps": manual_steps[:4],
            "provider": "improvement-local",
            "auto_run": False,
        }

    if request["mode"] == "remove":
        action = _scored_action("self_improvement", "improvement.remove_item", {"query": request["query"]})
        assert action is not None
        return {
            "response": f"I can remove the self-improvement item matching {request['query']} now.",
            "issue_signature": "self_improvement",
            "actions": [action],
            "manual_steps": [],
            "provider": "improvement-local",
            "auto_run": False,
        }

    if request["mode"] == "status":
        action = _scored_action("self_improvement", "improvement.update_status", {"query": request["query"], "status": request["status"]})
        assert action is not None
        return {
            "response": f"I can mark the self-improvement item matching {request['query']} as {request['status']} now.",
            "issue_signature": "self_improvement",
            "actions": [action],
            "manual_steps": [],
            "provider": "improvement-local",
            "auto_run": False,
        }

    payload, drafting_provider = _self_improvement_spec(request["instruction"], provider_preference)
    params = {
        "title": payload.get("title", ""),
        "summary": payload.get("summary", ""),
        "priority": payload.get("priority", "medium"),
        "status": "planned",
        "tags": payload.get("tags", []),
        "source": "user_request",
        "suggested_changes": payload.get("suggested_changes", []),
    }
    action = _scored_action("self_improvement", "improvement.save_item", params)
    assert action is not None
    manual_steps = []
    tags = payload.get("tags", []) if isinstance(payload.get("tags"), list) else []
    if tags:
        manual_steps.append("Tags: " + ", ".join(str(tag).strip() for tag in tags if str(tag).strip()))
    for change in payload.get("suggested_changes", [])[:2]:
        if str(change).strip():
            manual_steps.append(str(change).strip())
    return {
        "response": f"I turned that into a tracked self-improvement item called {payload.get('title', 'assistant upgrade')} and can save it now.",
        "issue_signature": "self_improvement",
        "actions": [action],
        "manual_steps": manual_steps[:4],
        "provider": f"improvement-{drafting_provider}",
        "auto_run": False,
    }


def capture_response_feedback_improvement(
    issue_signature: str,
    issue_text: str,
    response_text: str,
    action_keys: list[str] | None = None,
    provider_preference: str = "auto",
) -> dict[str, Any] | None:
    issue_text = str(issue_text or "").strip()
    response_text = str(response_text or "").strip()
    if not issue_text and not response_text:
        return None

    action_summary = ", ".join(str(key).strip() for key in (action_keys or []) if str(key).strip())
    instruction = (
        f"The user disliked this assistant response. "
        f"Issue signature: {issue_signature or 'general_support'}. "
        f"User issue text: {issue_text or 'n/a'}. "
        f"Assistant response: {response_text or 'n/a'}."
    )
    if action_summary:
        instruction += f" Suggested actions that were attached: {action_summary}."
    instruction += " Create a durable self-improvement item so the assistant gets better next time."

    payload, drafting_provider = _self_improvement_spec(instruction, provider_preference)
    saved = save_self_improvement(
        {
            "query": payload.get("title", ""),
            "title": payload.get("title") or (issue_text[:72] if issue_text else "Improve disliked response handling"),
            "summary": payload.get("summary") or instruction,
            "priority": payload.get("priority", "medium"),
            "status": "planned",
            "tags": payload.get("tags", []),
            "source": f"response_feedback:{issue_signature or 'general_support'}",
            "suggested_changes": payload.get("suggested_changes", []),
            "feedback_increment": 1,
            "last_feedback_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        }
    )
    saved["draft_provider"] = drafting_provider
    return saved


def _parse_builder_request(message: str) -> dict[str, str] | None:
    text = (message or "").strip()
    if not text:
        return None

    if BUILDER_LIST_TOOLS_PATTERN.match(text):
        return {"mode": "list"}

    remove_match = BUILDER_REMOVE_TOOL_PATTERN.match(text)
    if remove_match:
        query = str(remove_match.group("query") or "").strip(" .!?\"'")
        if query:
            return {"mode": "remove", "query": query}

    update_match = BUILDER_UPDATE_TOOL_PATTERN.match(text)
    if update_match:
        query = str(update_match.group("query") or "").strip(" .!?\"'")
        instruction = str(update_match.group("instruction") or "").strip(" .!?")
        if query and instruction:
            return {"mode": "update", "query": query, "instruction": instruction}

    add_match = BUILDER_ADD_TOOL_PATTERN.match(text)
    if add_match:
        instruction = str(add_match.group("instruction") or "").strip(" .!?")
        if instruction:
            return {"mode": "create", "instruction": instruction}

    return None


def _builder_tool_prompt(instruction: str, existing_tool: dict[str, Any] | None = None) -> str:
    existing_payload = ""
    if existing_tool:
        existing_payload = f"\nExisting tool to update:\n{json.dumps(existing_tool, ensure_ascii=True)}\n"
    return (
        "You design runtime tools for a Windows desktop assistant.\n"
        "Return strict JSON only.\n"
        "Schema: {\n"
        '  "label": string,\n'
        '  "summary": string,\n'
        '  "kind": "cmd" | "powershell" | "uri" | "url",\n'
        '  "requires_admin": boolean,\n'
        '  "risk": "none" | "low" | "medium" | "high",\n'
        '  "aliases": [string],\n'
        '  "command": [string],\n'
        '  "script": string,\n'
        '  "target": string\n'
        "}\n"
        "Rules:\n"
        "- Prefer uri/url/cmd over powershell when possible.\n"
        "- For kind=cmd, fill command and leave script/target empty.\n"
        "- For kind=powershell, fill script and leave command/target empty.\n"
        "- For kind=uri or kind=url, fill target and leave command/script empty.\n"
        "- Give short practical aliases that a human would type.\n"
        "- Use exact Windows-safe targets or commands, not placeholders.\n"
        "- If the instruction is about editing project files or code, powershell is allowed.\n"
        f"{existing_payload}"
        f"Instruction: {instruction}"
    )


def _openai_builder_tool_spec(instruction: str, existing_tool: dict[str, Any] | None = None) -> dict[str, Any] | None:
    client, _message = _get_openai_client()
    if client is None:
        return None
    try:
        response = client.responses.create(
            model=OPENAI_MODEL,
            input=_builder_tool_prompt(instruction, existing_tool),
            text={"format": {"type": "json_object"}},
        )
        raw_text = (getattr(response, "output_text", "") or "").strip()
        payload = json.loads(_extract_json(raw_text))
    except Exception as exc:
        _remember_runtime_error("openai", _friendly_provider_error("openai", exc))
        return None
    _clear_runtime_error("openai")
    return payload if isinstance(payload, dict) else None


def _gemini_builder_tool_spec(instruction: str, existing_tool: dict[str, Any] | None = None) -> dict[str, Any] | None:
    client, _message = _get_gemini_client()
    if client is None:
        return None
    try:
        request_kwargs: dict[str, Any] = {
            "model": GEMINI_MODEL,
            "contents": _builder_tool_prompt(instruction, existing_tool),
        }
        if genai_types is not None:
            request_kwargs["config"] = genai_types.GenerateContentConfig(response_mime_type="application/json")
        response = client.models.generate_content(**request_kwargs)
        raw_text = (response.text or "").strip()
        payload = json.loads(_extract_json(raw_text))
    except Exception as exc:
        _remember_runtime_error("gemini", _friendly_provider_error("gemini", exc))
        return None
    _clear_runtime_error("gemini")
    return payload if isinstance(payload, dict) else None


def _builder_tool_spec(instruction: str, provider_preference: str, existing_tool: dict[str, Any] | None = None) -> tuple[dict[str, Any] | None, str]:
    preferred = _normalize_provider_preference(provider_preference)
    _provider, _status, statuses = _resolve_provider(preferred)
    candidates: list[str] = []
    if preferred in {"openai", "gemini"}:
        candidates = [preferred]
    elif preferred in {"local", "online_db"}:
        return None, preferred
    else:
        for name in REMOTE_PROVIDER_ORDER:
            if statuses.get(name, {}).get("available"):
                candidates.append(name)

    for name in candidates:
        if name == "openai":
            payload = _openai_builder_tool_spec(instruction, existing_tool)
        else:
            payload = _gemini_builder_tool_spec(instruction, existing_tool)
        if payload:
            return payload, name
    return None, "local"


def _builder_tool_response(message: str, provider_preference: str) -> dict[str, Any] | None:
    request = _parse_builder_request(message)
    if request is None:
        return None

    if request["mode"] == "list":
        action = _scored_action("developer_builder", "builder.list_custom_tools", {})
        assert action is not None
        return {
            "response": "I can show the custom tools the assistant has learned so far.",
            "issue_signature": "developer_builder",
            "actions": [action],
            "manual_steps": [
                "These runtime tools can be added, updated, or removed without hardcoding them into the source first.",
            ],
            "provider": "builder-local",
            "auto_run": False,
        }

    if request["mode"] == "remove":
        action = _scored_action("developer_builder", "builder.remove_custom_tool", {"query": request["query"]})
        assert action is not None
        return {
            "response": f"I can remove the custom tool matching {request['query']} now.",
            "issue_signature": "developer_builder",
            "actions": [action],
            "manual_steps": [],
            "provider": "builder-local",
            "auto_run": False,
        }

    existing_tool = None
    if request["mode"] == "update":
        action_id = normalize_custom_tool_name(request["query"])
        if not action_id:
            return {
                "response": f"I could not find a learned custom tool matching {request['query']}.",
                "issue_signature": "developer_builder",
                "actions": [],
                "manual_steps": [
                    "Ask me to list custom tools first, then use one of those names or aliases in the update request.",
                ],
                "provider": "builder-local",
                "auto_run": False,
            }
        existing_tool = get_custom_tool(action_id) or {"id": action_id}

    payload, builder_provider = _builder_tool_spec(request["instruction"], provider_preference, existing_tool)
    if not payload:
        return {
            "response": "I could not design a new runtime tool right now because no remote builder model is available.",
            "issue_signature": "developer_builder",
            "actions": [],
            "manual_steps": [
                "Make sure OpenAI or Gemini is available, then try the builder request again.",
            ],
            "provider": "builder-local",
            "auto_run": False,
        }

    params = {
        "tool_id": (existing_tool or {}).get("id", ""),
        "label": payload.get("label", ""),
        "summary": payload.get("summary", ""),
        "kind": payload.get("kind", ""),
        "aliases": payload.get("aliases", []),
        "requires_admin": payload.get("requires_admin", False),
        "risk": payload.get("risk", "low"),
        "command": payload.get("command", []),
        "script": payload.get("script", ""),
        "target": payload.get("target", ""),
    }
    action = _scored_action("developer_builder", "builder.save_custom_tool", params)
    assert action is not None

    aliases = payload.get("aliases", []) if isinstance(payload.get("aliases"), list) else []
    alias_text = ", ".join(str(alias).strip() for alias in aliases if str(alias).strip())
    manual_steps = []
    if alias_text:
        manual_steps.append(f"Likely triggers: {alias_text}")
    if payload.get("kind") == "powershell":
        manual_steps.append("This learned tool uses PowerShell, so it can do deeper Windows or project-file work than a simple open command.")

    response = f"I designed a new runtime tool called {payload.get('label', 'custom tool')} and can save it now."
    if request["mode"] == "update":
        response = f"I redesigned the tool matching {request['query']} and can save the updated version now."

    return {
        "response": response,
        "issue_signature": "developer_builder",
        "actions": [action],
        "manual_steps": manual_steps[:4],
        "provider": f"builder-{builder_provider}",
        "auto_run": False,
    }


def _custom_tool_response(message: str) -> dict[str, Any] | None:
    tool = resolve_custom_tool_request(message)
    if not tool:
        return None
    action = _scored_action("desktop_controls", str(tool.get("id") or ""), {})
    if action is None:
        return None
    kind_label = str(tool.get("kind") or "tool").lower()
    return {
        "response": f"I can run the learned {kind_label} tool {tool.get('label', 'custom tool')} right away.",
        "issue_signature": "desktop_controls",
        "actions": [action],
        "manual_steps": [],
        "provider": "local-custom",
        "auto_run": False,
    }


def _routine_action_from_task(task: str) -> tuple[dict[str, Any], str] | None:
    nested = _direct_desktop_response(task, allow_greeting=False)
    if not nested:
        return None
    actions = list(nested.get("actions") or [])
    if not actions:
        return None
    action = actions[0]
    return action, str(nested.get("response") or "").strip()


def _parse_routine_request(message: str) -> dict[str, Any] | None:
    for pattern in ROUTINE_REQUEST_PATTERNS:
        match = pattern.match((message or "").strip())
        if not match:
            continue
        parsed_time = _parse_local_time(match.group("time"))
        if not parsed_time:
            continue
        time_hhmm, _target = parsed_time
        schedule_kind, days = _normalize_schedule_kind_and_days(match.group("schedule"))
        task = str(match.group("task") or "").strip(" .!?\"'")
        action_match = _routine_action_from_task(task)
        if not action_match:
            continue
        action, nested_response = action_match
        label = str(match.groupdict().get("label") or "").strip(" .!?\"'") or action.get("label", "Routine")
        return {
            "label": label,
            "schedule_kind": schedule_kind,
            "days": days,
            "time_hhmm": time_hhmm,
            "action_id": action["id"],
            "action_params": action.get("params", {}),
            "task_text": task,
            "task_response": nested_response,
        }
    return None


def _schedule_list_request(message: str) -> str | None:
    match = LIST_SCHEDULE_PATTERN.search(message or "")
    if not match:
        return None
    kind = str(match.group("kind") or "").strip().lower()
    if kind.endswith("s"):
        kind = kind[:-1]
    return kind


def _schedule_cancel_request(message: str) -> dict[str, str] | None:
    match = CANCEL_SCHEDULE_PATTERN.match((message or "").strip())
    if not match:
        return None
    kind = str(match.groupdict().get("kind") or "").strip().lower()
    query = str(match.groupdict().get("query") or "").strip(" .!?\"'")
    if not kind and not query:
        return None
    return {"kind": kind, "query": query}


def _schedule_response(message: str) -> dict[str, Any] | None:
    timer = _parse_timer_request(message)
    if timer is not None:
        action = _scored_action("automation_schedule", "schedule.create_timer", timer)
        assert action is not None
        duration_text = _format_duration_text(timer["seconds"])
        label = str(timer.get("label") or "").strip()
        response = f"I can start a timer for {duration_text} now."
        if label:
            response = f"I can start a timer for {duration_text} named {label} now."
        return {
            "response": response,
            "issue_signature": "automation_schedule",
            "actions": [action],
            "manual_steps": ["The local clock service will alert you when the timer finishes, even if the app window is not in front."],
            "provider": "local-direct",
            "auto_run": False,
        }

    alarm = _parse_alarm_request(message)
    if alarm is not None:
        action = _scored_action("automation_schedule", "schedule.create_alarm", {
            "time_iso": alarm["time_iso"],
            "label": alarm["label"],
        })
        assert action is not None
        response = f"I can set that alarm for {alarm['display_time']} now."
        relative_text = str(alarm.get("relative_text") or "").strip()
        if relative_text:
            response = f"I can set an alarm for {relative_text} from now."
        return {
            "response": response,
            "issue_signature": "automation_schedule",
            "actions": [action],
            "manual_steps": ["The local clock service will trigger a desktop alert when the alarm time arrives."],
            "provider": "local-direct",
            "auto_run": False,
        }

    routine = _parse_routine_request(message)
    if routine is not None:
        action = _scored_action("automation_schedule", "schedule.create_routine", {
            "label": routine["label"],
            "schedule_kind": routine["schedule_kind"],
            "time_hhmm": routine["time_hhmm"],
            "days": routine["days"],
            "action_id": routine["action_id"],
            "action_params": routine["action_params"],
        })
        assert action is not None
        when = (
            f"every {', '.join(routine['days'])} at {routine['time_hhmm']}"
            if routine["schedule_kind"] == "weekly"
            else f"every day at {routine['time_hhmm']}"
        )
        return {
            "response": f"I can create a routine for {routine['label']} that runs {when}.",
            "issue_signature": "automation_schedule",
            "actions": [action],
            "manual_steps": [
                f"Routine task: {routine['task_text']}",
                "This reuses the same local action layer the assistant already uses for apps, settings pages, and safe desktop commands.",
            ],
            "provider": "local-direct",
            "auto_run": False,
        }

    list_kind = _schedule_list_request(message)
    if list_kind:
        action = _scored_action("automation_schedule", "schedule.list_entries", {"kind": list_kind})
        assert action is not None
        return {
            "response": f"I can pull your current {list_kind}s now.",
            "issue_signature": "automation_schedule",
            "actions": [action],
            "manual_steps": [],
            "provider": "local-direct",
            "auto_run": False,
        }

    cancel_request = _schedule_cancel_request(message)
    if cancel_request and (cancel_request["kind"] or cancel_request["query"]):
        action = _scored_action("automation_schedule", "schedule.cancel_entry", cancel_request)
        assert action is not None
        target_text = cancel_request["kind"] or "automation"
        return {
            "response": f"I can cancel that {target_text} now.",
            "issue_signature": "automation_schedule",
            "actions": [action],
            "manual_steps": [],
            "provider": "local-direct",
            "auto_run": False,
        }

    return None


def _storage_pressure_response() -> dict[str, Any]:
    actions = _rank_actions(
        "storage_cleanup",
        [
            "storage.open_storage_settings",
            "storage.disk_cleanup",
            "config.open_apps_features",
        ],
    )
    return {
        "response": (
            "Your request sounds like the C drive is running low on space. "
            "I can start with the safest cleanup steps here: open Storage Settings, launch Disk Cleanup, and review large installed apps."
        ),
        "issue_signature": "storage_cleanup",
        "actions": actions,
        "manual_steps": [
            "Open Storage Settings first to see what is using space on the system drive.",
            "Use Disk Cleanup next for temporary files, update leftovers, and recycle bin cleanup.",
        ],
        "provider": "local-direct",
        "auto_run": False,
    }


def _maybe_attach_exact_command(message: str, result: dict[str, Any]) -> dict[str, Any]:
    if not _wants_exact_command(message):
        return result

    previews: list[str] = []
    for action in list(result.get("actions", []))[:3]:
        try:
            preview = command_preview(action.get("id", ""), action.get("params", {}))
        except Exception:
            preview = None
        if not preview:
            continue
        shell = str(preview.get("shell", "")).strip().lower()
        shell_label = {
            "cmd": "Command Prompt",
            "powershell": "PowerShell",
            "uri": "URI target",
            "url": "URL",
            "media": "Media target",
        }.get(shell, shell.title() or "Command")
        previews.append(f"Exact {shell_label}: {preview.get('command', '')}")

    if not previews:
        return result

    manual_steps = [step for step in result.get("manual_steps", []) if isinstance(step, str)]
    merged_steps: list[str] = []
    seen_steps: set[str] = set()
    for step in previews + manual_steps:
        normalized = step.strip().lower()
        if not normalized or normalized in seen_steps:
            continue
        seen_steps.add(normalized)
        merged_steps.append(step)
    result["manual_steps"] = merged_steps[:4]
    response = str(result.get("response", "")).strip()
    if response and "exact" not in response.lower():
        result["response"] = f"{response} I also included the exact command or target below."
    result["force_manual"] = True
    return result


def _apply_response_memory(message: str, result: dict[str, Any]) -> dict[str, Any]:
    issue_signature = str(result.get("issue_signature", "")).strip() or "general_support"
    memory = response_feedback_context(issue_signature, message)
    blocked_action_keys = _normalize_blocked_action_keys(set(memory.get("blocked_action_keys", set())))
    blocked_response_hashes = set(memory.get("blocked_response_hashes", set()))

    actions = list(result.get("actions", []))
    filtered_actions = [action for action in actions if _action_memory_key(action) not in blocked_action_keys]
    blocked_actions_removed = len(filtered_actions) != len(actions)
    blocked_response = _assistant_response_hash(str(result.get("response", ""))) in blocked_response_hashes

    if blocked_actions_removed:
        result["actions"] = filtered_actions

    if blocked_actions_removed and filtered_actions:
        manual_steps = [step for step in result.get("manual_steps", []) if isinstance(step, str)]
        manual_steps.insert(
            0,
            "I skipped an approach you previously marked as unhelpful and moved the remaining options higher.",
        )
        result["manual_steps"] = manual_steps[:4]
        if result.get("provider") == "local":
            result["provider"] = "local-ranked"

    if blocked_response or (blocked_actions_removed and not filtered_actions):
        result["response"] = (
            "I am not repeating the same answer you marked as unhelpful for a similar issue. "
            "I can try a different path now, or I can give you the exact PowerShell, Command Prompt, winget, or Chocolatey command for the older approach if you still want it."
        )
        result["actions"] = filtered_actions
        result["manual_steps"] = [
            "Tell me what changed after the earlier attempt so I can switch to a different fix path.",
            "If you still want the older approach, ask for the exact command and I will give it directly.",
        ]
        result["provider"] = "local-memory"
        result["auto_run"] = False

    return result


def _finalize_chat_result(message: str, result: dict[str, Any], *, allow_refresh: bool) -> dict[str, Any]:
    result = _apply_response_memory(message, result)
    _seed_actions(result["issue_signature"], result.get("actions", []))
    result["auto_run"] = _should_auto_run(result)
    result["system_summary"] = _system_snapshot(allow_refresh=allow_refresh)
    result.pop("force_manual", None)
    return result


def _looks_like_follow_up(message: str) -> bool:
    normalized = (message or "").strip().lower()
    if not normalized:
        return False
    return len(normalized.split()) <= 14 and bool(FOLLOW_UP_CONTEXT_PATTERN.search(normalized))


def _resolve_issue_signature(message: str, context: str) -> str:
    message_signature = detect_issue_signature(message)
    if message_signature != "general_support":
        return message_signature

    if _looks_like_follow_up(message) and context.strip():
        context_signature = detect_issue_signature(context)
        if context_signature != "general_support":
            return context_signature

    return "general_support"


def _wants_exact_command(message: str) -> bool:
    return bool(EXACT_COMMAND_PATTERN.search(message or ""))


def _install_tool_response(message: str) -> dict[str, Any] | None:
    normalized = (message or "").strip().lower()
    if not normalized:
        return None

    tool_name = normalize_install_tool_name(normalized)
    if not tool_name and any(token in normalized for token in ("christitus", "chirstitus", "chris titus", "winutil", "win util")):
        tool_name = "christitus_winutil"
    if not tool_name:
        return None

    details = get_install_tool_details(tool_name)
    if not details:
        return None

    actions = _rank_actions(
        "desktop_controls",
        [
            "tool.open_christitus_winutil_docs",
            "tool.run_christitus_winutil",
        ],
    )
    manual_steps = []
    command = str(details.get("command", "")).strip()
    if command:
        manual_steps.append(f"Exact PowerShell command: {command}")
    docs_url = str(details.get("docs_url", "")).strip()
    if docs_url:
        manual_steps.append("Use the documentation link first if you want to review what the tool changes before running it.")

    response = (
        f"I recognized this as a request for {details.get('label', 'that tool')}. "
        "I can open the official docs first, or prepare the official PowerShell launcher below."
    )
    if _wants_exact_command(message) and command:
        response = (
            f"I recognized this as a request for {details.get('label', 'that tool')}. "
            "The exact PowerShell command is included below, and I also prepared the official docs/run options."
        )

    return {
        "response": response,
        "issue_signature": "desktop_controls",
        "actions": actions,
        "manual_steps": manual_steps[:4],
        "provider": "local-direct",
        "auto_run": False,
    }


def _direct_desktop_response(message: str, *, allow_greeting: bool = True) -> dict[str, Any] | None:
    normalized = (message or "").strip().lower()
    if not normalized:
        return None

    if allow_greeting and _is_simple_greeting(message):
        return _greeting_response()

    current_time = _current_time_response(message)
    if current_time is not None:
        return current_time

    custom_tool = _custom_tool_response(message)
    if custom_tool is not None:
        return custom_tool

    media = _media_play_response(message)
    if media is not None:
        return media

    transport = _media_transport_response(message)
    if transport is not None:
        return transport

    install_tool = _install_tool_response(message)
    if install_tool is not None:
        return install_tool

    schedule = _schedule_response(message)
    if schedule is not None:
        return schedule

    env_var = _environment_variable_response(message)
    if env_var is not None:
        return env_var

    if STORAGE_PRESSURE_PATTERN.search(normalized):
        return _storage_pressure_response()

    toggle_request = _extract_toggle_request(message)
    if toggle_request is not None:
        action_id, enabled = toggle_request
        action = _scored_action("desktop_controls", action_id, {"enabled": enabled})
        assert action is not None
        feature_label = TOGGLE_TARGET_LABELS[action_id]
        state_label = "on" if enabled else "off"
        return {
            "response": f"I can turn {feature_label} {state_label} on this PC. Because this can disconnect devices or networks, it stays as a reviewed system action.",
            "issue_signature": "desktop_controls",
            "actions": [action],
            "manual_steps": _toggle_manual_steps(action_id, enabled),
            "provider": "local-direct",
            "auto_run": False,
        }

    open_target = _extract_open_request_target(message)
    if open_target:
        app = normalize_known_app_name(open_target)
        if app:
            action = _scored_action("desktop_controls", "app.open_known", {"app": app})
            assert action is not None
            return {
                "response": f"I can open {action['label'].replace('Open ', '')} for you right away. Approve the action below if you want to launch it.",
                "issue_signature": "desktop_controls",
                "actions": [action],
                "manual_steps": [],
                "provider": "local-direct",
                "auto_run": False,
            }
        custom_tool_id = normalize_custom_tool_name(open_target)
        if custom_tool_id:
            action = _scored_action("desktop_controls", custom_tool_id, {})
            assert action is not None
            return {
                "response": f"I can run the learned tool {action['label']} for you right away.",
                "issue_signature": "desktop_controls",
                "actions": [action],
                "manual_steps": [],
                "provider": "local-custom",
                "auto_run": False,
            }
        platform = normalize_media_platform(open_target)
        if platform:
            action = _scored_action("desktop_controls", "media.open_platform_home", {"platform": platform})
            assert action is not None
            return {
                "response": f"I can open {action['label'].replace('Open ', '')} for you right away.",
                "issue_signature": "desktop_controls",
                "actions": [action],
                "manual_steps": [],
                "provider": "local-direct",
                "auto_run": False,
            }
        website_query = _extract_website_search_query(open_target)
        if website_query:
            action = _scored_action("desktop_controls", "web.open_website_search", {"query": website_query})
            assert action is not None
            return {
                "response": f"I can open the official website results for {website_query} in your default browser right away.",
                "issue_signature": "desktop_controls",
                "actions": [action],
                "manual_steps": [],
                "provider": "local-direct",
                "auto_run": False,
            }
        return _unsupported_open_response(open_target)

    volume_match = VOLUME_PATTERN.search(normalized)
    if volume_match:
        percent = max(0, min(100, int(volume_match.group(1))))
        action = _scored_action("desktop_controls", "audio.set_volume", {"percent": percent})
        assert action is not None
        return {
            "response": f"I can change the system volume to {percent}% for you. Review the action below and approve it if that is the level you want.",
            "issue_signature": "desktop_controls",
            "actions": [action],
            "manual_steps": ["If you want a different level after it runs, tell me the new percentage."],
            "provider": "local-direct",
            "auto_run": False,
        }

    brightness_match = BRIGHTNESS_PATTERN.search(normalized)
    if brightness_match:
        percent = max(0, min(100, int(brightness_match.group(1))))
        action = _scored_action("desktop_controls", "display.set_brightness", {"percent": percent})
        assert action is not None
        return {
            "response": f"I can set the display brightness to {percent}% on supported Windows devices. Approve the action below if you want me to do it now.",
            "issue_signature": "desktop_controls",
            "actions": [action],
            "manual_steps": ["Some external monitors do not expose software brightness controls to Windows."],
            "provider": "local-direct",
            "auto_run": False,
        }

    if any(token in normalized for token in ("mute", "unmute")) and "microphone" not in normalized:
        muted = "unmute" not in normalized
        action = _scored_action("desktop_controls", "audio.toggle_mute", {"muted": muted})
        assert action is not None
        return {
            "response": "I can change the speaker mute state locally. Review the action below and approve it if this is what you want.",
            "issue_signature": "desktop_controls",
            "actions": [action],
            "manual_steps": [],
            "provider": "local-direct",
            "auto_run": False,
        }

    microphone_issue = MICROPHONE_PATTERN.search(normalized) and (FAILURE_PATTERN.search(normalized) or ACCESS_PATTERN.search(normalized))
    app_self_issue = SELF_APP_PATTERN.search(normalized) and (
        MICROPHONE_PATTERN.search(normalized)
        or "api offline" in normalized
        or "backend unavailable" in normalized
        or "permission denied" in normalized
    )

    if microphone_issue or app_self_issue:
        issue_signature = "ctrl_you_self_heal" if app_self_issue else "microphone_device"
        actions = _rank_actions(
            issue_signature,
            [
                "privacy.open_microphone_settings",
                "privacy.enable_microphone_access",
                "audio.open_sound_settings",
                "driver.scan_devices",
                "config.open_device_manager",
                "driver.start_windows_update_scan",
            ],
        )
        return {
            "response": (
                "I can start the Ctrl + You self-heal path for microphone access: open Windows microphone privacy settings, review the desktop-app permission, and then re-check the input device state."
                if app_self_issue
                else "I can start with microphone-specific fixes instead of generic repair steps: open microphone privacy settings, review the input device, and refresh the device state."
            ),
            "issue_signature": issue_signature,
            "actions": actions,
            "manual_steps": [
                "Windows may not list Ctrl + You as its own microphone toggle. For desktop apps, use 'Let desktop apps access your microphone'.",
                "If the mic still shows denied after that, open Sound settings and confirm the correct input device is selected.",
                "If it still stays unavailable, run the device scan or open Device Manager next.",
            ],
            "provider": "local-direct",
            "auto_run": False,
        }

    if CAMERA_PATTERN.search(normalized) and (ACCESS_PATTERN.search(normalized) or any(phrase in normalized for phrase in (
        "camera not working",
        "camera is not working",
        "camera isn't working",
        "cannot access camera",
        "can't access camera",
        "camera blocked",
    ))):
        actions = _rank_actions(
            "camera_microphone",
            [
                "privacy.enable_camera_access",
                "driver.scan_devices",
                "driver.start_windows_update_scan",
                "driver.install_windows_updates",
                "config.open_device_manager",
            ],
        )
        return {
            "response": "I can start with the common Windows fixes for a blocked camera: enable camera privacy access, rescan devices, and then trigger Windows Update driver checks. Approve the action you want to run first.",
            "issue_signature": "camera_microphone",
            "actions": actions,
            "manual_steps": [
                "If the camera still stays blocked after privacy is enabled, run the device scan next.",
                "If Windows finds a better driver, approve the update install action after the scan.",
            ],
            "provider": "local-direct",
            "auto_run": False,
        }

    if MICROPHONE_PATTERN.search(normalized) and ACCESS_PATTERN.search(normalized):
        actions = _rank_actions(
            "camera_microphone",
            [
                "privacy.enable_microphone_access",
                "driver.scan_devices",
                "driver.start_windows_update_scan",
                "config.open_device_manager",
            ],
        )
        return {
            "response": "I can turn microphone access back on and then help Windows re-check the device state. Approve the action you want to run first.",
            "issue_signature": "camera_microphone",
            "actions": actions,
            "manual_steps": ["If the mic still fails, run the device scan or open Device Manager next."],
            "provider": "local-direct",
            "auto_run": False,
        }

    if DRIVER_PATTERN.search(normalized) and any(word in normalized for word in ("update", "install", "reinstall", "scan", "fix")):
        actions = _rank_actions(
            "driver_device",
            [
                "driver.scan_devices",
                "driver.start_windows_update_scan",
                "driver.install_windows_updates",
                "config.open_device_manager",
                "config.open_windows_update",
            ],
        )
        return {
            "response": "I can start the safer automated driver-recovery flow here: rescan devices, ask Windows Update to check for drivers, and then install any available update packages you approve.",
            "issue_signature": "driver_device",
            "actions": actions,
            "manual_steps": [
                "Use the scan first for missing or recently connected devices.",
                "Use the install action only after you are ready for Windows Update to apply packages.",
            ],
            "provider": "local-direct",
            "auto_run": False,
        }

    return None


def _local_response(issue_signature: str) -> dict[str, Any]:
    profile = get_issue_profile(issue_signature)
    actions = _rank_actions(issue_signature, _default_actions_for_signature(issue_signature))
    _seed_actions(issue_signature, actions)

    if issue_signature == "assistant_overview":
        response = "I can keep chatting with you here and switch into fix mode whenever you describe a Windows problem or a desktop command."
        manual_steps = [
            "Examples: 'wifi connected but no internet', 'camera blocked by privacy', 'set brightness to 40%', or 'play Numb on Spotify'.",
            "If you want the exact PowerShell, cmd, winget, or choco command for something, ask for it directly."
        ]
    elif issue_signature == "general_support":
        response = (
            "I can handle normal chat here too. Ask a question naturally, and if the message turns into a Windows issue or a desktop task, "
            "I will switch to the safest fix or action path automatically."
        )
        manual_steps = [
            "You can ask follow-up questions about earlier messages in this chat, and I will use that context when the new message looks like a follow-up.",
            "You can also use prompts like 'open notepad', 'set volume to 50%', 'what are stop words', or 'play Interstellar on Prime Video'.",
            "If you want a manual command instead of a button, ask for the exact PowerShell, cmd, winget, or choco command.",
        ]
    else:
        top_label = actions[0]["label"] if actions else "the top-ranked fix below"
        response = (
            f"This sounds closest to '{profile['language']}'. I sorted the options below by what has worked best so far, "
            f"starting with {top_label}."
        )
        manual_steps = [
            "Priority 1: start with the first action that matches what you want to fix.",
            f"Priority 2: {profile['fix']}",
            "Priority 3: if it still fails, tell me exactly what changed or paste the full error text and I will go deeper.",
        ]

    return {
        "response": response,
        "issue_signature": issue_signature,
        "actions": actions,
        "manual_steps": manual_steps,
        "provider": "local",
        "auto_run": False,
    }


def _build_model_prompt(message: str, issue_signature: str, context: str) -> str:
    snapshot = _system_snapshot()
    remembered = top_actions(issue_signature, limit=5)
    remembered_summary = [
        {
            "action_id": row["action"].get("id", row["action_id"]),
            "params": row["action"].get("params", {}),
            "score": row["score"],
            "success_count": row["success_count"],
            "failure_count": row["failure_count"],
        }
        for row in remembered
    ]

    return (
        "You are Ctrl + You, a chat-first Windows desktop assistant.\n"
        "Carry conversation memory naturally, but answer the current user message first.\n"
        "If the current message is general conversation or a broad factual question unrelated to the PC, answer it directly and helpfully instead of refusing just because it is not a Windows task.\n"
        "If the current message is a Windows error, fix request, or desktop command, switch into troubleshooter mode and prioritize the safest approved local action.\n"
        "Only recommend actions from the approved action registry below. Never invent commands, keyboard control, mouse control, or registry edits.\n"
        "You may return parameterized actions for approved local controls such as volume, brightness, mute, media transport, app launch tasks, website opens, and media platform actions.\n"
        "For broad knowledge answers, it is valid to return no actions and no manual steps.\n"
        "Format chat text cleanly for a desktop chat UI: use short paragraphs, blank lines between sections, markdown headings only when helpful, and one item per line for lists.\n"
        "If you provide a list, write each numbered or bulleted item on its own line. Do not collapse a whole list into one long paragraph.\n"
        "Favor the highest-likelihood successful action first, then concise manual steps.\n"
        "Return strict JSON only. No markdown.\n"
        "Schema: {\"response\": string, \"issue_signature\": string, \"actions\": [{\"id\": string, \"params\": object}], \"manual_steps\": [string]}\n"
        f"Detected issue signature: {issue_signature}\n"
        f"User context: {context or 'none'}\n"
        f"System snapshot: {json.dumps(snapshot, ensure_ascii=True)}\n"
        f"Remembered successful actions: {json.dumps(remembered_summary, ensure_ascii=True)}\n"
        "Approved action registry:\n"
        f"{catalog_for_prompt()}\n"
        f"User message: {message}"
    )


def _parse_model_payload(payload: dict[str, Any], fallback_signature: str, provider_name: str) -> dict[str, Any]:
    response_text = str(payload.get("response", "")).strip()
    suggested_signature = str(payload.get("issue_signature", fallback_signature)).strip() or fallback_signature
    if suggested_signature not in ISSUE_PROFILES:
        suggested_signature = fallback_signature

    raw_actions = payload.get("actions", [])
    if not isinstance(raw_actions, list):
        raw_actions = []

    action_specs: list[Any] = []
    for item in raw_actions:
        if isinstance(item, str):
            action_specs.append(item)
        elif isinstance(item, dict):
            action_id = str(item.get("id", "")).strip()
            if action_id:
                action_specs.append({"id": action_id, "params": item.get("params", {})})

    manual_steps = [step for step in payload.get("manual_steps", []) if isinstance(step, str)]
    if suggested_signature == "assistant_overview":
        action_specs = []
    ranked = _rank_actions(suggested_signature, action_specs or _default_actions_for_signature(suggested_signature))
    _seed_actions(suggested_signature, ranked)

    return {
        "response": response_text or "I reviewed the request and picked the safest actions I can offer on this PC.",
        "issue_signature": suggested_signature,
        "actions": ranked,
        "manual_steps": manual_steps[:4],
        "provider": provider_name,
        "auto_run": False,
    }


def _openai_response(message: str, issue_signature: str, context: str) -> dict[str, Any] | None:
    client, _message = _get_openai_client()
    if client is None:
        return None

    try:
        response = client.responses.create(
            model=OPENAI_MODEL,
            input=_build_model_prompt(message, issue_signature, context),
            text={
                "format": {"type": "json_object"},
            },
        )
        raw_text = (getattr(response, "output_text", "") or "").strip()
        payload = json.loads(_extract_json(raw_text))
    except json.JSONDecodeError:
        _remember_runtime_error("openai", "OpenAI returned invalid JSON. Falling back to the local assistant.")
        return None
    except Exception as exc:
        _remember_runtime_error("openai", _friendly_provider_error("openai", exc))
        return None

    _clear_runtime_error("openai")
    return _parse_model_payload(payload, issue_signature, "openai")


def _gemini_response(message: str, issue_signature: str, context: str) -> dict[str, Any] | None:
    client, _message = _get_gemini_client()
    if client is None:
        return None

    request_kwargs: dict[str, Any] = {
        "model": GEMINI_MODEL,
        "contents": _build_model_prompt(message, issue_signature, context),
    }
    if genai_types is not None:
        request_kwargs["config"] = genai_types.GenerateContentConfig(
            response_mime_type="application/json"
        )

    retry_delays = (0.8, 1.6)
    for attempt in range(len(retry_delays) + 1):
        try:
            response = client.models.generate_content(**request_kwargs)
            raw_text = (response.text or "").strip()
            payload = json.loads(_extract_json(raw_text))
            _clear_runtime_error("gemini")
            return _parse_model_payload(payload, issue_signature, "gemini")
        except json.JSONDecodeError:
            _remember_runtime_error("gemini", "Gemini returned an invalid structured response. Falling back to the local assistant.")
            return None
        except Exception as exc:
            friendly_error = _friendly_provider_error("gemini", exc)
            retryable = "retry in a moment" in friendly_error.lower()
            if retryable and attempt < len(retry_delays):
                time.sleep(retry_delays[attempt])
                continue
            _remember_runtime_error("gemini", friendly_error)
            return None

    return None


def _remote_response(message: str, issue_signature: str, context: str, provider_preference: str) -> dict[str, Any] | None:
    provider, _status, _statuses = _resolve_provider(provider_preference)
    if provider == "online_db":
        return _online_db_response(message, issue_signature, context)
    if provider == "openai":
        return _openai_response(message, issue_signature, context)
    if provider == "gemini":
        return _gemini_response(message, issue_signature, context)
    return None


def _preferred_chat_provider(provider_preference: str, issue_signature: str) -> str:
    normalized = _normalize_provider_preference(provider_preference)
    selected_provider, _selected_status, statuses = _resolve_provider(normalized)

    if normalized in {"openai", "gemini", "local", "online_db"}:
        return normalized

    if issue_signature not in {"general_support", "assistant_overview"}:
        return selected_provider

    if statuses["online_db"]["available"]:
        return "online_db"

    return selected_provider


def _provider_only_fallback(provider_name: str, statuses: dict[str, dict[str, Any]], error_message: str = "") -> dict[str, Any]:
    status = statuses.get(provider_name) or _local_status()
    if provider_name == "online_db":
        return {
            "response": "Online DB mode is selected. I can use free web knowledge or open live search, but I will not jump to Gemini or OpenAI from this mode.",
            "issue_signature": "general_support",
            "actions": [],
            "manual_steps": [
                "Ask a factual or current-information question, or ask me to search/open a site.",
                "Switch back to Auto, Gemini, or OpenAI if you want a full model-style answer instead.",
            ],
            "provider": "online_db",
            "auto_run": False,
        }

    active_error = str(error_message or "").strip()
    status_message = str(status.get("message", f"{provider_name.title()} is unavailable.") or "").strip()
    if active_error:
        configured = bool(status.get("available"))
        manual_steps = [active_error]
        if configured and status_message and status_message != active_error:
            manual_steps.append(status_message)
        manual_steps.append("Retry in a moment, or switch providers if you want another answer path.")
        return {
            "response": (
                f"{provider_name.title()} is configured, but this request could not be completed right now."
                if configured
                else f"{provider_name.title()} only mode is selected, and that provider is not available right now."
            ),
            "issue_signature": "general_support",
            "actions": [],
            "manual_steps": manual_steps,
            "provider": provider_name,
            "auto_run": False,
        }

    return {
        "response": f"{provider_name.title()} only mode is selected, and that provider is not available right now.",
        "issue_signature": "general_support",
        "actions": [],
        "manual_steps": [
            status.get("message", f"{provider_name.title()} is unavailable."),
            "Switch providers if you want me to answer with another path.",
        ],
        "provider": provider_name,
        "auto_run": False,
    }


def _gemini_online_db_escape_hatch(message: str, issue_signature: str, context: str) -> dict[str, Any] | None:
    runtime_error = str(_recent_runtime_error("gemini") or "").strip()
    if issue_signature not in {"general_support", "assistant_overview"}:
        return None
    if not runtime_error or "retry in a moment" not in runtime_error.lower():
        return None

    online_db_result = _online_db_response(message, issue_signature, context)
    if online_db_result is None:
        return None

    manual_steps = list(online_db_result.get("manual_steps") or [])
    manual_steps.insert(0, f"Gemini is temporarily overloaded, so I switched this broad factual request to the free online-db path. {runtime_error}")
    online_db_result["manual_steps"] = manual_steps[:4]
    return online_db_result


def transcribe_audio(audio_bytes: bytes, mime_type: str, provider_preference: str = "auto") -> dict[str, str]:
    provider, status, _statuses = _resolve_provider(provider_preference)
    if provider != "openai":
        raise RuntimeError("Voice transcription is currently available through OpenAI in this build.")

    client, message = _get_openai_client()
    if client is None:
        raise RuntimeError(message or "OpenAI transcription is not available.")

    extension = {
        "audio/webm": ".webm",
        "audio/mp4": ".m4a",
        "audio/mpeg": ".mp3",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/ogg": ".ogg",
    }.get(mime_type.lower(), ".webm")
    audio_stream = io.BytesIO(audio_bytes)
    audio_stream.name = f"voice{extension}"

    try:
        transcript = client.audio.transcriptions.create(
            model=OPENAI_TRANSCRIBE_MODEL,
            file=audio_stream,
            language=OPENAI_TRANSCRIBE_LANGUAGE,
            prompt=(
                "Transcribe short English desktop assistant commands and casual English chat. "
                "Expected phrases include hello, open calculator, share screen, go live, stop voice, "
                "set timer, open settings, and Windows troubleshooting terms. Do not translate."
            ),
        )
    except Exception as exc:
        friendly_error = _friendly_provider_error("openai", exc)
        _remember_runtime_error("openai", friendly_error)
        raise RuntimeError(friendly_error) from exc

    text = transcript if isinstance(transcript, str) else str(getattr(transcript, "text", "")).strip()
    if not text:
        raise RuntimeError("No speech was transcribed from the recording.")

    _clear_runtime_error("openai")
    return {
        "provider": provider,
        "transcript": text,
        "model": OPENAI_TRANSCRIBE_MODEL,
        "message": status["message"],
    }


def synthesize_speech(
    text: str,
    provider_preference: str = "auto",
    voice_profile: str = "neutral",
    voice_engine: str = "auto",
) -> dict[str, str]:
    _selected_provider, _selected_status, provider_statuses = _resolve_provider(provider_preference)
    normalized_engine = _normalize_tts_engine(voice_engine)
    engine_chain = _resolve_tts_engine_chain(normalized_engine, voice_profile, provider_statuses)
    if not engine_chain:
        raise RuntimeError("Browser voice playback is handled directly in the desktop app. Choose Auto or another engine for backend speech.")

    failures: list[str] = []
    for engine in engine_chain:
        try:
            return _synthesize_with_engine(engine, text, voice_profile)
        except RuntimeError as exc:
            failures.append(f"{TTS_ENGINE_LABELS.get(engine, engine)}: {exc}")
            if normalized_engine != "auto":
                break

    if len(failures) == 1:
        raise RuntimeError(failures[0])
    if failures:
        raise RuntimeError(f"No configured voice engine succeeded. {' | '.join(failures[:3])}")
    raise RuntimeError("No voice engine could be selected for this request.")


def chat_reply(
    message: str,
    context: str = "",
    *,
    prefer_gemini: bool = False,
    provider_preference: str = "auto",
) -> dict[str, Any]:
    issue_signature = _resolve_issue_signature(message, context)
    normalized_provider = "gemini" if prefer_gemini and provider_preference == "auto" else _normalize_provider_preference(provider_preference)
    _selected_provider, _selected_status, provider_statuses = _resolve_provider(normalized_provider)
    strict_provider = normalized_provider in {"openai", "gemini", "online_db", "local"}
    chat_provider = _preferred_chat_provider(normalized_provider, issue_signature)
    prefer_remote_general_chat = chat_provider not in {"local", "online_db"} and issue_signature in {"general_support", "assistant_overview"}

    embedded_command = _embedded_command_response(message, context)
    if embedded_command is not None:
        embedded_command = _maybe_attach_exact_command(message, embedded_command)
        return _finalize_chat_result(message, embedded_command, allow_refresh=False)

    builder = _builder_tool_response(message, chat_provider)
    if builder is not None:
        return _finalize_chat_result(message, builder, allow_refresh=False)

    self_improvement = _self_improvement_response(message, chat_provider)
    if self_improvement is not None:
        return _finalize_chat_result(message, self_improvement, allow_refresh=False)

    direct = _direct_desktop_response(message, allow_greeting=not prefer_remote_general_chat)
    if direct is not None:
        direct = _maybe_attach_exact_command(message, direct)
        return _finalize_chat_result(message, direct, allow_refresh=False)

    diagnostic = _diagnostic_issue_response(message, issue_signature)
    if diagnostic is not None:
        diagnostic = _maybe_attach_exact_command(message, diagnostic)
        return _finalize_chat_result(message, diagnostic, allow_refresh=True)

    if chat_provider != "local":
        result = _remote_response(message, issue_signature, context, chat_provider)
        if result is not None:
            result = _maybe_attach_exact_command(message, result)
            return _finalize_chat_result(message, result, allow_refresh=True)
        if strict_provider and normalized_provider == "gemini":
            online_db_result = _gemini_online_db_escape_hatch(message, issue_signature, context)
            if online_db_result is not None:
                online_db_result = _maybe_attach_exact_command(message, online_db_result)
                return _finalize_chat_result(message, online_db_result, allow_refresh=True)
        if strict_provider and normalized_provider != "local":
            return _finalize_chat_result(
                message,
                _provider_only_fallback(
                    normalized_provider,
                    provider_statuses,
                    error_message=_recent_runtime_error(normalized_provider) or "",
                ),
                allow_refresh=False,
            )

    price_query = _price_query_response(message)
    if price_query is not None:
        price_query = _maybe_attach_exact_command(message, price_query)
        return _finalize_chat_result(message, price_query, allow_refresh=False)

    local_chat = _local_general_chat_response(message, context)
    if local_chat is not None:
        local_chat = _maybe_attach_exact_command(message, local_chat)
        return _finalize_chat_result(message, local_chat, allow_refresh=False)

    if strict_provider and normalized_provider == "local":
        return _finalize_chat_result(
            message,
            {
                "response": "Local-only mode is selected. I can keep using local knowledge, commands, and fix flows, but I will not jump to online search or paid models from this mode.",
                "issue_signature": "general_support",
                "actions": [],
                "manual_steps": [
                    "Switch to Auto, Online DB, Gemini, or OpenAI if you want a broader answer path.",
                ],
                "provider": "local",
                "auto_run": False,
            },
            allow_refresh=False,
        )

    result = _local_response(issue_signature)
    result = _maybe_attach_exact_command(message, result)

    return _finalize_chat_result(message, result, allow_refresh=True)

