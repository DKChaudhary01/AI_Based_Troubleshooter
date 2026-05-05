from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from runtime_paths import runtime_data_dir

SCAN_DIR = runtime_data_dir() / "deep-clean-scans"
MEMORY_PATH = runtime_data_dir() / "deep-clean-memory.json"

RISK_RANK = {
    "ultra_safe": 0,
    "safe": 1,
    "medium": 2,
    "risky": 3,
    "admin": 4,
}

DEFAULT_SCAN_ENTRY_LIMIT = 70000
TOP_AREA_ENTRY_LIMIT = 28000
DELETE_ENTRY_LIMIT = 140000
OLD_TEMP_SECONDS = 60 * 60 * 6

CACHE_DIR_NAMES = {
    "cache",
    "code cache",
    "gpucache",
    "shadercache",
    "grshadercache",
    "dawncache",
    "crashpad",
    "crash dumps",
    "crashdumps",
    "dxcache",
    "glcache",
    "dcomputecache",
}

DELETE_CONTENTS_ALLOWED_NAMES = {
    "cache",
    "code cache",
    "gpucache",
    "shadercache",
    "grshadercache",
    "dawncache",
    "reports",
    "crash dumps",
    "crashdumps",
    "dxcache",
    "glcache",
    "dcomputecache",
    "temp",
    "tmp",
    "logs",
    "download",
}

DELETE_TREE_ALLOWED_NAMES = {
    ".next",
    ".parcel-cache",
    ".turbo",
    "dist",
    "node_modules",
    "target",
}

DEV_OUTPUT_NAMES = {
    ".next",
    ".parcel-cache",
    ".turbo",
    "dist",
    "node_modules",
    "target",
}

PROJECT_ROOT_HINTS = {
    "code",
    "dev",
    "development",
    "project",
    "projects",
    "repo",
    "repos",
    "source",
    "src",
    "workspace",
    "workspaces",
}


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _bytes_to_human(value: int | float) -> str:
    size = float(max(int(value or 0), 0))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            precision = 0 if unit == "B" or size >= 10 else 1
            return f"{size:.{precision}f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


def _safe_resolve(path: Path) -> Path:
    try:
        return path.resolve()
    except OSError:
        return path.absolute()


def _path_key(path: Path | str) -> str:
    return str(_safe_resolve(Path(path))).rstrip("\\/").lower()


def _normalize_drive(value: str | None) -> Path:
    raw = str(value or "").strip()
    if not raw:
        raw = os.environ.get("SystemDrive") or "C:"
    if re.fullmatch(r"[a-zA-Z]", raw):
        raw = f"{raw}:\\"
    elif re.fullmatch(r"[a-zA-Z]:", raw):
        raw = f"{raw}\\"
    root = Path(raw)
    if not str(root).endswith("\\"):
        cleaned = str(root).rstrip("\\/")
        root = Path(f"{cleaned}\\")
    if not root.exists():
        raise FileNotFoundError(f"Drive {raw} is not available.")
    return root


def _same_drive(path: Path, drive_root: Path) -> bool:
    try:
        return str(_safe_resolve(path).drive).lower() == str(_safe_resolve(drive_root).drive).lower()
    except OSError:
        return False


def _unique_existing(paths: list[Path], drive_root: Path | None = None) -> list[Path]:
    items: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        if not path:
            continue
        try:
            resolved = _safe_resolve(path)
        except OSError:
            resolved = path
        key = _path_key(resolved)
        if key in seen or not resolved.exists():
            continue
        if drive_root is not None and not _same_drive(resolved, drive_root):
            continue
        seen.add(key)
        items.append(resolved)
    return items


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)
    return Path(value) if value else None


def _standard_roots(drive_root: Path) -> dict[str, Path]:
    home = Path.home()
    local = _env_path("LOCALAPPDATA") or home / "AppData" / "Local"
    roaming = _env_path("APPDATA") or home / "AppData" / "Roaming"
    program_data = _env_path("PROGRAMDATA") or Path(r"C:\ProgramData")
    windir = _env_path("WINDIR") or Path(r"C:\Windows")
    program_files = _env_path("ProgramFiles") or Path(r"C:\Program Files")
    program_files_x86 = _env_path("ProgramFiles(x86)") or Path(r"C:\Program Files (x86)")
    temp = _env_path("TEMP") or local / "Temp"
    return {
        "drive": _safe_resolve(drive_root),
        "home": _safe_resolve(home),
        "local": _safe_resolve(local),
        "roaming": _safe_resolve(roaming),
        "program_data": _safe_resolve(program_data),
        "windows": _safe_resolve(windir),
        "program_files": _safe_resolve(program_files),
        "program_files_x86": _safe_resolve(program_files_x86),
        "temp": _safe_resolve(temp),
    }


def _protected_exact_paths(roots: dict[str, Path]) -> set[str]:
    home = roots["home"]
    drive = roots["drive"]
    protected = {
        _path_key(drive),
        _path_key(home),
        _path_key(roots["windows"]),
        _path_key(roots["program_files"]),
        _path_key(roots["program_files_x86"]),
        _path_key(roots["program_data"]),
        _path_key(home / "Desktop"),
        _path_key(home / "Documents"),
        _path_key(home / "Downloads"),
        _path_key(home / "Pictures"),
        _path_key(home / "Videos"),
        _path_key(home / "Music"),
        _path_key(roots["local"] / "Google" / "Chrome" / "User Data"),
        _path_key(roots["local"] / "Microsoft" / "Edge" / "User Data"),
        _path_key(roots["local"] / "BraveSoftware" / "Brave-Browser" / "User Data"),
    }
    for child in home.iterdir() if home.exists() else []:
        if child.is_dir() and child.name.lower() in {"onedrive", "dropbox", "google drive", "icloud drive"}:
            protected.add(_path_key(child))
    return protected


def _is_under(path: Path, parent: Path) -> bool:
    try:
        _safe_resolve(path).relative_to(_safe_resolve(parent))
        return True
    except ValueError:
        return False
    except OSError:
        return False


def _scan_size(
    path: Path,
    *,
    older_than_seconds: int | None = None,
    max_entries: int = DEFAULT_SCAN_ENTRY_LIMIT,
    deadline_at: float | None = None,
) -> dict[str, Any]:
    path = _safe_resolve(path)
    total = 0
    file_count = 0
    dir_count = 0
    entries_seen = 0
    truncated = False
    cutoff = time.time() - older_than_seconds if older_than_seconds else None

    if not path.exists():
        return {"bytes": 0, "files": 0, "dirs": 0, "truncated": False}

    if path.is_file():
        try:
            stat = path.stat()
        except OSError:
            return {"bytes": 0, "files": 0, "dirs": 0, "truncated": False}
        if cutoff is not None and stat.st_mtime > cutoff:
            return {"bytes": 0, "files": 0, "dirs": 0, "truncated": False}
        return {"bytes": int(stat.st_size), "files": 1, "dirs": 0, "truncated": False}

    stack = [path]
    while stack:
        if deadline_at is not None and time.monotonic() > deadline_at:
            truncated = True
            break
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    entries_seen += 1
                    if entries_seen > max_entries:
                        truncated = True
                        break
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            dir_count += 1
                            stack.append(Path(entry.path))
                            continue
                        stat = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if cutoff is not None and stat.st_mtime > cutoff:
                        continue
                    file_count += 1
                    total += int(stat.st_size)
        except OSError:
            continue
        if truncated:
            break

    return {"bytes": total, "files": file_count, "dirs": dir_count, "truncated": truncated}


def _candidate_id(category: str, paths: list[Path], title: str) -> str:
    fingerprint = "|".join([category, title, *[_path_key(path) for path in paths]])
    digest = hashlib.sha1(fingerprint.encode("utf-8", errors="ignore")).hexdigest()[:12]
    return f"{category}-{digest}"


def _make_candidate(
    *,
    title: str,
    category: str,
    risk: str,
    paths: list[Path],
    summary: str,
    what_you_lose: str,
    why_recommended: str,
    action_type: str,
    executable: bool,
    requires_admin: bool = False,
    default_selected: bool = False,
    badge: str = "",
    size: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    existing = _unique_existing(paths)
    if not existing:
        return None

    if size is None:
        total = 0
        file_count = 0
        dir_count = 0
        truncated = False
        deadline = time.monotonic() + 7.5
        for path in existing:
            stat = _scan_size(path, max_entries=DEFAULT_SCAN_ENTRY_LIMIT, deadline_at=deadline)
            total += int(stat["bytes"])
            file_count += int(stat["files"])
            dir_count += int(stat["dirs"])
            truncated = truncated or bool(stat["truncated"])
    else:
        total = int(size.get("bytes") or 0)
        file_count = int(size.get("files") or 0)
        dir_count = int(size.get("dirs") or 0)
        truncated = bool(size.get("truncated"))

    if total <= 0 and action_type != "manual":
        return None

    return {
        "id": _candidate_id(category, existing, title),
        "title": title,
        "category": category,
        "risk": risk,
        "requires_admin": requires_admin,
        "estimated_bytes": total,
        "estimated_human": _bytes_to_human(total),
        "file_count": file_count,
        "dir_count": dir_count,
        "truncated": truncated,
        "paths": [str(path) for path in existing[:60]],
        "path_count": len(existing),
        "summary": summary,
        "what_you_lose": what_you_lose,
        "why_recommended": why_recommended,
        "action_type": action_type,
        "executable": executable and not requires_admin,
        "default_selected": default_selected,
        "selected_by_default": False,
        "badge": badge,
    }


def _find_named_dirs(root: Path, names: set[str], *, max_depth: int = 4, limit: int = 80) -> list[Path]:
    found: list[Path] = []
    if not root.exists() or not root.is_dir():
        return found

    root = _safe_resolve(root)
    stack: list[tuple[Path, int]] = [(root, 0)]
    seen = 0
    while stack and len(found) < limit and seen < 12000:
        current, depth = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    seen += 1
                    if seen >= 12000 or len(found) >= limit:
                        break
                    try:
                        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                            continue
                    except OSError:
                        continue
                    child = Path(entry.path)
                    name = child.name.lower()
                    if name in names:
                        found.append(child)
                        continue
                    if depth < max_depth:
                        stack.append((child, depth + 1))
        except OSError:
            continue
    return _unique_existing(found)


def _find_project_roots(roots: dict[str, Path], drive_root: Path) -> list[Path]:
    home = roots["home"]
    candidates = [
        home / "Projects",
        home / "projects",
        home / "Desktop" / "Projects",
        home / "Documents" / "Projects",
        home / "source",
        home / "repos",
        home / "workspace",
        roots["drive"] / "Projects",
        roots["drive"] / "Dev",
        roots["drive"] / "Repos",
        roots["drive"] / "Source",
        roots["drive"] / "Workspace",
    ]

    for parent in [home / "Desktop", home / "Documents", roots["drive"]]:
        if not parent.exists() or not _same_drive(parent, drive_root):
            continue
        try:
            for child in parent.iterdir():
                if not child.is_dir():
                    continue
                name = child.name.lower()
                if any(hint in name for hint in PROJECT_ROOT_HINTS):
                    candidates.append(child)
        except OSError:
            continue

    return _unique_existing(candidates, drive_root)


def _discover_browser_caches(roots: dict[str, Path], drive_root: Path) -> list[Path]:
    local = roots["local"]
    roaming = roots["roaming"]
    browser_roots = [
        local / "Google" / "Chrome" / "User Data",
        local / "Microsoft" / "Edge" / "User Data",
        local / "BraveSoftware" / "Brave-Browser" / "User Data",
        local / "Vivaldi" / "User Data",
        local / "Opera Software",
        roaming / "Mozilla" / "Firefox" / "Profiles",
    ]
    paths: list[Path] = []
    for root in _unique_existing(browser_roots, drive_root):
        paths.extend(_find_named_dirs(root, CACHE_DIR_NAMES, max_depth=4, limit=100))
    return _unique_existing(paths, drive_root)


def _discover_electron_app_caches(roots: dict[str, Path], drive_root: Path) -> list[Path]:
    paths: list[Path] = []
    app_roots = _unique_existing([roots["local"], roots["roaming"]], drive_root)
    likely_app_dirs: list[Path] = []
    for root in app_roots:
        try:
            for child in root.iterdir():
                if not child.is_dir():
                    continue
                name = child.name.lower()
                if name in {"microsoft", "google", "bravesoftware", "packages", "temp"}:
                    continue
                likely_app_dirs.append(child)
        except OSError:
            continue
    for root in likely_app_dirs[:120]:
        paths.extend(_find_named_dirs(root, {"cache", "code cache", "gpucache", "logs"}, max_depth=3, limit=20))
    return _unique_existing(paths, drive_root)[:120]


def _discover_dev_outputs(roots: dict[str, Path], drive_root: Path) -> list[Path]:
    found: list[Path] = []
    for root in _find_project_roots(roots, drive_root)[:20]:
        found.extend(_find_named_dirs(root, DEV_OUTPUT_NAMES, max_depth=5, limit=100))
    return _unique_existing(found, drive_root)[:140]


def _discover_large_files(roots: dict[str, Path], drive_root: Path) -> list[dict[str, Any]]:
    search_roots = _unique_existing(
        [
            roots["home"] / "Desktop",
            roots["home"] / "Documents",
            roots["home"] / "Downloads",
            roots["home"] / "Videos",
            roots["home"] / "Pictures",
        ],
        drive_root,
    )
    results: list[dict[str, Any]] = []
    seen = 0
    min_size = 350 * 1024 * 1024
    deadline = time.monotonic() + 4.5
    for root in search_roots:
        for current, dirs, files in os.walk(root):
            if time.monotonic() > deadline or seen > 55000:
                break
            dirs[:] = [name for name in dirs if name.lower() not in {"node_modules", ".git", "target"}]
            for name in files:
                seen += 1
                path = Path(current) / name
                try:
                    stat = path.stat()
                except OSError:
                    continue
                if stat.st_size >= min_size:
                    results.append(
                        {
                            "path": str(path),
                            "bytes": int(stat.st_size),
                            "human": _bytes_to_human(int(stat.st_size)),
                            "name": path.name,
                        }
                    )
    results.sort(key=lambda item: item["bytes"], reverse=True)
    return results[:12]


def _top_level_areas(drive_root: Path) -> list[dict[str, Any]]:
    areas: list[dict[str, Any]] = []
    deadline = time.monotonic() + 7.0
    try:
        children = [child for child in drive_root.iterdir() if child.exists()]
    except OSError:
        children = []

    for child in children[:80]:
        if time.monotonic() > deadline:
            break
        try:
            stat = _scan_size(child, max_entries=TOP_AREA_ENTRY_LIMIT, deadline_at=deadline)
        except OSError:
            continue
        areas.append(
            {
                "path": str(child),
                "estimated_bytes": int(stat["bytes"]),
                "estimated_human": _bytes_to_human(int(stat["bytes"])),
                "truncated": bool(stat["truncated"]),
                "kind": "folder" if child.is_dir() else "file",
            }
        )
    areas.sort(key=lambda item: item["estimated_bytes"], reverse=True)
    return areas[:12]


def _drive_snapshot(drive_root: Path) -> dict[str, Any]:
    usage = shutil.disk_usage(str(drive_root))
    free_percent = round((usage.free / usage.total) * 100, 1) if usage.total else 0
    return {
        "path": str(drive_root),
        "total_bytes": int(usage.total),
        "used_bytes": int(usage.used),
        "free_bytes": int(usage.free),
        "total_human": _bytes_to_human(usage.total),
        "used_human": _bytes_to_human(usage.used),
        "free_human": _bytes_to_human(usage.free),
        "free_percent": free_percent,
    }


def _load_memory() -> dict[str, Any]:
    try:
        return json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"category_hits": {}, "successful_categories": {}, "last_scan": {}}


def _save_memory(memory: dict[str, Any]) -> None:
    MEMORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    MEMORY_PATH.write_text(json.dumps(memory, indent=2), encoding="utf-8")


def _memory_boost(category: str, memory: dict[str, Any]) -> int:
    hits = memory.get("successful_categories") or {}
    value = hits.get(category) or {}
    if not isinstance(value, dict):
        return 0
    return min(int(value.get("runs") or 0), 5)


def _apply_default_selection(candidates: list[dict[str, Any]], risk_mode: str) -> None:
    threshold = RISK_RANK.get(risk_mode, RISK_RANK["safe"])
    for item in candidates:
        risk_value = RISK_RANK.get(str(item.get("risk") or "safe"), 1)
        item["selected_by_default"] = bool(
            item.get("default_selected")
            and item.get("executable")
            and not item.get("requires_admin")
            and risk_value <= threshold
        )


def _sort_candidates(candidates: list[dict[str, Any]], memory: dict[str, Any]) -> list[dict[str, Any]]:
    for item in candidates:
        risk = str(item.get("risk") or "safe")
        size = int(item.get("estimated_bytes") or 0)
        safety_boost = 18_000_000_000 if item.get("selected_by_default") else 0
        executable_boost = 3_000_000_000 if item.get("executable") else 0
        item["_sort_score"] = (
            safety_boost
            + executable_boost
            + _memory_boost(str(item.get("category") or ""), memory) * 2_000_000_000
            + min(size, 15_000_000_000)
            - RISK_RANK.get(risk, 2) * 2_250_000_000
        )
    candidates.sort(key=lambda item: item.get("_sort_score", 0), reverse=True)
    for item in candidates:
        item.pop("_sort_score", None)
    return candidates


def _planner_summary(
    *,
    drive: dict[str, Any],
    candidates: list[dict[str, Any]],
    top_areas: list[dict[str, Any]],
    memory: dict[str, Any],
) -> dict[str, Any]:
    total_default = sum(int(item.get("estimated_bytes") or 0) for item in candidates if item.get("selected_by_default"))
    total_visible = sum(int(item.get("estimated_bytes") or 0) for item in candidates)
    best = candidates[0] if candidates else None
    memory_hits = sorted(
        (memory.get("successful_categories") or {}).items(),
        key=lambda pair: int(pair[1].get("runs") or 0) if isinstance(pair[1], dict) else 0,
        reverse=True,
    )
    remembered = [key.replace("_", " ") for key, value in memory_hits[:3] if isinstance(value, dict) and value.get("runs")]
    return {
        "provider": "local-deep-clean-intelligence",
        "headline": (
            f"{drive['path']} has {drive['free_human']} free. "
            f"I found {_bytes_to_human(total_visible)} of reviewable cleanup opportunities."
        ),
        "summary": (
            f"The safest selected plan can reclaim about {_bytes_to_human(total_default)} without touching personal files, "
            "logins, app preferences, Windows component stores, or whole profile folders."
        ),
        "best_first": best["title"] if best else "No strong cleanup target found",
        "memory_note": (
            f"I boosted checks for {', '.join(remembered)} because this machine has benefited from them before."
            if remembered
            else "I will learn from completed cleanups and check recurring space patterns earlier next time."
        ),
        "top_area_note": (
            f"Biggest sampled area: {top_areas[0]['path']} at {top_areas[0]['estimated_human']}."
            if top_areas
            else "No large top-level areas could be sampled on this drive."
        ),
        "guardrails": [
            "Whole browser profiles, OneDrive/cloud roots, WinSxS, Installer, DriverStore, and Program Files roots are never auto-deleted.",
            "Risky and admin items are shown as plans unless a dedicated elevated action is available.",
            "Medium items explain what will be rebuilt or lost before you select them.",
        ],
    }


def _try_openai_planner_summary(
    *,
    local_plan: dict[str, Any],
    drive: dict[str, Any],
    candidates: list[dict[str, Any]],
    top_areas: list[dict[str, Any]],
) -> dict[str, Any] | None:
    try:
        from assistant import OPENAI_MODEL, _get_openai_client
    except Exception:
        return None

    client, _message = _get_openai_client()
    if client is None:
        return None

    compact_candidates = [
        {
            "title": item.get("title"),
            "category": item.get("category"),
            "risk": item.get("risk"),
            "estimated_human": item.get("estimated_human"),
            "executable": item.get("executable"),
            "selected_by_default": item.get("selected_by_default"),
            "tradeoff": item.get("what_you_lose"),
        }
        for item in candidates[:10]
    ]
    compact_areas = [
        {
            "name": Path(str(item.get("path") or "")).name or str(item.get("path") or ""),
            "estimated_human": item.get("estimated_human"),
            "kind": item.get("kind"),
            "truncated": item.get("truncated"),
        }
        for item in top_areas[:6]
    ]
    prompt = {
        "role": "system",
        "content": (
            "You are the CTRL+YOU Deep Clean planning layer. Return only compact JSON with keys: "
            "headline, summary, best_first, memory_note, top_area_note, guardrails. "
            "Be practical, safety-first, and do not invent paths or deletion actions. "
            "Never tell the user to delete WinSxS, Installer, DriverStore, Program Files roots, "
            "whole browser profiles, or cloud-sync roots."
        ),
    }
    user_payload = {
        "drive": {
            "path": drive.get("path"),
            "free_human": drive.get("free_human"),
            "free_percent": drive.get("free_percent"),
        },
        "local_plan": local_plan,
        "candidates": compact_candidates,
        "top_areas": compact_areas,
    }

    try:
        response = client.responses.create(
            model=OPENAI_MODEL,
            input=[
                prompt,
                {
                    "role": "user",
                    "content": json.dumps(user_payload, ensure_ascii=True),
                },
            ],
            text={"format": {"type": "json_object"}},
        )
        raw_text = (getattr(response, "output_text", "") or "").strip()
        payload = json.loads(raw_text)
    except Exception:
        return None

    if not isinstance(payload, dict):
        return None

    guardrails = payload.get("guardrails")
    if not isinstance(guardrails, list) or not guardrails:
        guardrails = local_plan.get("guardrails") or []

    return {
        "provider": "openai",
        "headline": str(payload.get("headline") or local_plan.get("headline") or ""),
        "summary": str(payload.get("summary") or local_plan.get("summary") or ""),
        "best_first": str(payload.get("best_first") or local_plan.get("best_first") or ""),
        "memory_note": str(payload.get("memory_note") or local_plan.get("memory_note") or ""),
        "top_area_note": str(payload.get("top_area_note") or local_plan.get("top_area_note") or ""),
        "guardrails": [str(item) for item in guardrails[:5]],
    }


def scan_deep_clean(*, drive: str = "", risk_mode: str = "safe") -> dict[str, Any]:
    drive_root = _normalize_drive(drive)
    risk_mode = str(risk_mode or "safe").strip().lower()
    if risk_mode not in RISK_RANK:
        risk_mode = "safe"

    started = time.monotonic()
    SCAN_DIR.mkdir(parents=True, exist_ok=True)
    roots = _standard_roots(drive_root)
    memory = _load_memory()
    candidates: list[dict[str, Any]] = []

    def add(candidate: dict[str, Any] | None) -> None:
        if candidate is not None:
            candidates.append(candidate)

    temp_paths = _unique_existing(
        [
            roots["temp"],
            roots["local"] / "Temp",
            roots["windows"] / "Temp",
        ],
        drive_root,
    )
    if temp_paths:
        total = {"bytes": 0, "files": 0, "dirs": 0, "truncated": False}
        for path in temp_paths:
            size = _scan_size(path, older_than_seconds=OLD_TEMP_SECONDS, max_entries=DEFAULT_SCAN_ENTRY_LIMIT)
            total["bytes"] += int(size["bytes"])
            total["files"] += int(size["files"])
            total["dirs"] += int(size["dirs"])
            total["truncated"] = total["truncated"] or bool(size["truncated"])
        add(
            _make_candidate(
                title="Old temporary files",
                category="temporary_files",
                risk="ultra_safe",
                paths=temp_paths,
                summary="Deletes temp files older than six hours from the current user, local app temp, and Windows temp folders when present.",
                what_you_lose="Nothing intentional. Apps may recreate temp files if they still need them; files in use are skipped.",
                why_recommended="This is the lowest-risk reclaim path and does not touch saved documents, profiles, or app preferences.",
                action_type="delete_contents",
                executable=True,
                default_selected=True,
                badge="minimum risk",
                size=total,
            )
        )

    browser_caches = _discover_browser_caches(roots, drive_root)
    add(
        _make_candidate(
            title="Browser cache without profile data",
            category="browser_caches",
            risk="safe",
            paths=browser_caches,
            summary="Clears browser cache folders such as Cache, Code Cache, GPUCache, and crash reports, but never whole User Data/profile folders.",
            what_you_lose="Some websites may reload assets more slowly once. Logins, bookmarks, extensions, and browser profiles stay intact.",
            why_recommended="Browser caches commonly grow quietly and are safe to rebuild.",
            action_type="delete_contents",
            executable=True,
            default_selected=True,
            badge="keeps logins",
        )
    )

    electron_caches = _discover_electron_app_caches(roots, drive_root)
    add(
        _make_candidate(
            title="Desktop app cache and log folders",
            category="app_caches",
            risk="safe",
            paths=electron_caches,
            summary="Finds rebuildable Cache, Code Cache, GPUCache, and Logs folders under installed desktop app data.",
            what_you_lose="Apps may rebuild thumbnails or web assets. Account data and app settings are not targeted.",
            why_recommended="Electron and web-wrapped desktop apps can leave hundreds of MBs of rebuildable cache.",
            action_type="delete_contents",
            executable=True,
            default_selected=False,
            badge="review first",
        )
    )

    gpu_paths = _unique_existing(
        [
            roots["local"] / "NVIDIA" / "DXCache",
            roots["local"] / "NVIDIA" / "GLCache",
            roots["local"] / "NVIDIA" / "DComputeCache",
            roots["local"] / "AMD" / "DxCache",
            roots["local"] / "AMD" / "GLCache",
            roots["local"] / "Intel" / "ShaderCache",
        ],
        drive_root,
    )
    add(
        _make_candidate(
            title="GPU shader caches",
            category="gpu_shader_caches",
            risk="safe",
            paths=gpu_paths,
            summary="Clears GPU shader and compute caches that graphics drivers and games can rebuild.",
            what_you_lose="Some games/apps may stutter briefly the next time shaders are rebuilt.",
            why_recommended="These folders are usually not the driver itself, only rebuildable cache.",
            action_type="delete_contents",
            executable=True,
            default_selected=True,
            badge="game cache",
        )
    )

    package_paths = _unique_existing(
        [
            roots["local"] / "pip" / "Cache",
            roots["roaming"] / "pip" / "Cache",
            roots["roaming"] / "npm-cache",
            roots["local"] / "npm-cache",
            roots["local"] / "Yarn" / "Cache",
            roots["local"] / "pnpm-store",
            roots["home"] / ".cargo" / "registry" / "cache",
            roots["home"] / ".cargo" / "git" / "checkouts",
            roots["home"] / ".gradle" / "caches",
        ],
        drive_root,
    )
    add(
        _make_candidate(
            title="Developer package caches",
            category="dev_package_caches",
            risk="medium",
            paths=package_paths,
            summary="Finds package-manager caches for Python, Node, Rust, Gradle, and similar developer tooling when those folders exist.",
            what_you_lose="Future installs/builds may download dependencies again. Existing source files are not targeted.",
            why_recommended="Developer caches are often large and rebuildable, but they can slow the next build/install.",
            action_type="delete_contents",
            executable=True,
            default_selected=False,
            badge="re-download later",
        )
    )

    dev_outputs = _discover_dev_outputs(roots, drive_root)
    add(
        _make_candidate(
            title="Rebuildable project outputs",
            category="dev_build_outputs",
            risk="medium",
            paths=dev_outputs,
            summary="Looks for common build output folders such as target, node_modules, dist, .next, .turbo, and .parcel-cache under detected project/workspace roots.",
            what_you_lose="The next run/build may take longer because dependencies or compiled artifacts must be rebuilt.",
            why_recommended="This is often the biggest safe developer-machine cleanup after normal caches are gone.",
            action_type="delete_tree",
            executable=True,
            default_selected=False,
            badge="rebuildable",
        )
    )

    android_avds = _unique_existing([roots["home"] / ".android" / "avd"], drive_root)
    android_candidates: list[Path] = []
    for root in android_avds:
        try:
            android_candidates.extend([child for child in root.iterdir() if child.is_dir() and child.suffix.lower() == ".avd"])
        except OSError:
            continue
    add(
        _make_candidate(
            title="Android emulator virtual devices",
            category="android_emulators",
            risk="medium",
            paths=android_candidates,
            summary="Finds Android emulator AVD image folders dynamically when they exist for this user.",
            what_you_lose="Deleted virtual devices, snapshots, and emulator local state. You can recreate/download emulator images later.",
            why_recommended="This machine previously had large Android emulator data, so future scans check this family early.",
            action_type="delete_tree",
            executable=True,
            default_selected=False,
            badge="large but destructive",
        )
    )

    windows_update = _unique_existing([roots["windows"] / "SoftwareDistribution" / "Download"], drive_root)
    add(
        _make_candidate(
            title="Windows Update download cache",
            category="windows_update_cache",
            risk="admin",
            paths=windows_update,
            summary="Old update payloads can be removed after stopping Windows Update services from an elevated shell.",
            what_you_lose="Windows Update may re-download packages. If an update is mid-install, wait before cleaning this.",
            why_recommended="This is a known high-impact cache, but it needs a dedicated admin/UAC cleanup path.",
            action_type="manual",
            executable=False,
            requires_admin=True,
            default_selected=False,
            badge="UAC needed",
        )
    )

    hiberfil = drive_root / "hiberfil.sys"
    add(
        _make_candidate(
            title="Hibernation file",
            category="hibernation",
            risk="risky",
            paths=[hiberfil],
            summary="Disabling hibernation can free the hiberfil.sys allocation on this drive.",
            what_you_lose="Hibernate and Fast Startup behavior can change. Keep this if you use hibernation.",
            why_recommended="Only consider this when storage is critical and you do not rely on hibernate.",
            action_type="manual",
            executable=False,
            default_selected=False,
            badge="manual decision",
        )
    )

    large_files = _discover_large_files(roots, drive_root)
    if large_files:
        large_paths = [Path(item["path"]) for item in large_files]
        add(
            _make_candidate(
                title="Large personal files to review",
                category="large_file_review",
                risk="risky",
                paths=large_paths,
                summary="Shows large user files for review only. The optimizer will not delete them automatically.",
                what_you_lose="Depends on what you choose manually; these may be videos, archives, installers, or project exports.",
                why_recommended="After safe caches are gone, large personal files are often the next meaningful space win.",
                action_type="manual",
                executable=False,
                default_selected=False,
                badge="review only",
            )
        )

    candidates = [item for item in candidates if item and (int(item.get("estimated_bytes") or 0) > 0 or item.get("action_type") == "manual")]
    _apply_default_selection(candidates, risk_mode)
    candidates = _sort_candidates(candidates, memory)

    top_areas = _top_level_areas(drive_root)
    drive_snapshot = _drive_snapshot(drive_root)
    scan_id = f"{int(time.time() * 1000)}-{uuid.uuid4().hex[:8]}"
    local_plan = _planner_summary(drive=drive_snapshot, candidates=candidates, top_areas=top_areas, memory=memory)
    planner = _try_openai_planner_summary(
        local_plan=local_plan,
        drive=drive_snapshot,
        candidates=candidates,
        top_areas=top_areas,
    ) or local_plan

    payload = {
        "scan_id": scan_id,
        "scanned_at": _now_iso(),
        "duration_seconds": round(time.monotonic() - started, 2),
        "risk_mode": risk_mode,
        "drive": drive_snapshot,
        "top_areas": top_areas,
        "candidates": candidates,
        "large_files": large_files,
        "planner": planner,
        "memory": {
            "last_scan": memory.get("last_scan") or {},
            "successful_categories": memory.get("successful_categories") or {},
        },
    }

    (SCAN_DIR / f"{scan_id}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    memory["last_scan"] = {
        "at": payload["scanned_at"],
        "drive": drive_snapshot["path"],
        "candidate_count": len(candidates),
        "best_category": candidates[0]["category"] if candidates else "",
    }
    _save_memory(memory)
    return payload


def _load_scan(scan_id: str) -> dict[str, Any]:
    clean_id = re.sub(r"[^a-zA-Z0-9._-]", "", str(scan_id or ""))
    if not clean_id:
        raise FileNotFoundError("A deep clean scan id is required.")
    path = SCAN_DIR / f"{clean_id}.json"
    if not path.exists():
        raise FileNotFoundError("Deep clean scan was not found. Run a fresh scan first.")
    return json.loads(path.read_text(encoding="utf-8"))


def _delete_contents(path: Path, *, older_than_seconds: int | None = None) -> dict[str, Any]:
    reclaimed = 0
    deleted_files = 0
    deleted_dirs = 0
    failures = 0
    entries = 0
    cutoff = time.time() - older_than_seconds if older_than_seconds else None
    path = _safe_resolve(path)

    if not path.exists():
        return {"reclaimed": 0, "files": 0, "dirs": 0, "failures": 0}

    if path.is_file():
        try:
            stat = path.stat()
            if cutoff is None or stat.st_mtime <= cutoff:
                reclaimed += int(stat.st_size)
                path.unlink()
                deleted_files += 1
        except OSError:
            failures += 1
        return {"reclaimed": reclaimed, "files": deleted_files, "dirs": deleted_dirs, "failures": failures}

    for current_root, dirs, files in os.walk(path, topdown=False):
        entries += len(dirs) + len(files)
        if entries > DELETE_ENTRY_LIMIT:
            failures += 1
            break
        for name in files:
            file_path = Path(current_root) / name
            try:
                stat = file_path.stat()
            except OSError:
                continue
            if cutoff is not None and stat.st_mtime > cutoff:
                continue
            try:
                reclaimed += int(stat.st_size)
                file_path.unlink()
                deleted_files += 1
            except OSError:
                failures += 1
        for name in dirs:
            dir_path = Path(current_root) / name
            try:
                dir_path.rmdir()
                deleted_dirs += 1
            except OSError:
                continue
    return {"reclaimed": reclaimed, "files": deleted_files, "dirs": deleted_dirs, "failures": failures}


def _delete_tree(path: Path) -> dict[str, Any]:
    before = _scan_size(path, max_entries=DELETE_ENTRY_LIMIT)
    try:
        if path.is_file():
            path.unlink()
        else:
            shutil.rmtree(path)
        return {
            "reclaimed": int(before["bytes"]),
            "files": int(before["files"]),
            "dirs": int(before["dirs"]),
            "failures": 0,
        }
    except OSError:
        return {"reclaimed": 0, "files": 0, "dirs": 0, "failures": 1}


def _is_path_safe_for_candidate(path: Path, candidate: dict[str, Any], roots: dict[str, Path]) -> tuple[bool, str]:
    path = _safe_resolve(path)
    if not path.exists():
        return False, "missing"
    if path.is_symlink():
        return False, "symlink skipped"
    key = _path_key(path)
    if key in _protected_exact_paths(roots):
        return False, "protected root"
    lowered_parts = {part.lower() for part in path.parts}
    if {"winsxs", "installer", "driverstore", "system32"} & lowered_parts:
        return False, "protected Windows component path"
    action_type = str(candidate.get("action_type") or "")
    name = path.name.lower()
    if action_type == "delete_contents":
        if name in DELETE_CONTENTS_ALLOWED_NAMES:
            return True, ""
        if any(_is_under(path, temp_root) or _path_key(path) == _path_key(temp_root) for temp_root in [roots["temp"], roots["local"] / "Temp", roots["windows"] / "Temp"]):
            return True, ""
        if str(path).lower().endswith(r"softwaredistribution\download"):
            return False, "admin cleanup required"
        return False, "folder is not an allowlisted cache/temp target"
    if action_type == "delete_tree":
        if name in DELETE_TREE_ALLOWED_NAMES or path.suffix.lower() == ".avd":
            return True, ""
        return False, "folder is not an allowlisted rebuildable target"
    return False, "manual candidate"


def _update_memory_after_run(selected: list[dict[str, Any]], reclaimed: int) -> None:
    memory = _load_memory()
    bucket = memory.setdefault("successful_categories", {})
    for item in selected:
        category = str(item.get("category") or "unknown")
        current = bucket.setdefault(category, {"runs": 0, "reclaimed_bytes": 0, "last_at": ""})
        current["runs"] = int(current.get("runs") or 0) + 1
        current["reclaimed_bytes"] = int(current.get("reclaimed_bytes") or 0) + int(item.get("_actual_reclaimed") or 0)
        current["last_at"] = _now_iso()
    memory["last_run"] = {"at": _now_iso(), "reclaimed_bytes": reclaimed}
    _save_memory(memory)


def run_deep_clean(*, scan_id: str, candidate_ids: list[str]) -> dict[str, Any]:
    scan = _load_scan(scan_id)
    requested = {str(item) for item in candidate_ids if str(item).strip()}
    candidates = [item for item in scan.get("candidates", []) if item.get("id") in requested]
    if not candidates:
        return {
            "scan_id": scan_id,
            "ran_at": _now_iso(),
            "status": "blocked",
            "results": [],
            "reclaimed_bytes": 0,
            "reclaimed_human": "0 B",
            "message": "No executable deep-clean candidates were selected.",
            "drive": scan.get("drive") or {},
        }

    drive_root = _normalize_drive((scan.get("drive") or {}).get("path") or "")
    roots = _standard_roots(drive_root)
    results: list[dict[str, Any]] = []
    reclaimed_total = 0
    executed: list[dict[str, Any]] = []

    for candidate in candidates:
        if not candidate.get("executable"):
            results.append(
                {
                    "id": candidate.get("id"),
                    "title": candidate.get("title"),
                    "status": "blocked",
                    "output": "This candidate is informational, risky, or requires admin/UAC, so Deep Clean did not run it automatically.",
                    "reclaimed_bytes": 0,
                    "reclaimed_human": "0 B",
                }
            )
            continue

        candidate_reclaimed = 0
        files = 0
        dirs = 0
        failures = 0
        skipped: list[str] = []
        for raw_path in candidate.get("paths") or []:
            path = Path(str(raw_path))
            allowed, reason = _is_path_safe_for_candidate(path, candidate, roots)
            if not allowed:
                skipped.append(f"{path}: {reason}")
                continue
            if candidate.get("category") == "temporary_files":
                outcome = _delete_contents(path, older_than_seconds=OLD_TEMP_SECONDS)
            elif candidate.get("action_type") == "delete_contents":
                outcome = _delete_contents(path)
            elif candidate.get("action_type") == "delete_tree":
                outcome = _delete_tree(path)
            else:
                outcome = {"reclaimed": 0, "files": 0, "dirs": 0, "failures": 1}
            candidate_reclaimed += int(outcome["reclaimed"])
            files += int(outcome["files"])
            dirs += int(outcome["dirs"])
            failures += int(outcome["failures"])

        candidate["_actual_reclaimed"] = candidate_reclaimed
        reclaimed_total += candidate_reclaimed
        if candidate_reclaimed > 0 or files or dirs:
            executed.append(candidate)

        if failures and candidate_reclaimed:
            status = "partial"
        elif failures and not candidate_reclaimed:
            status = "failed"
        elif skipped and not candidate_reclaimed:
            status = "blocked"
        else:
            status = "completed"

        detail = f"Recovered about {_bytes_to_human(candidate_reclaimed)} by deleting {files} file(s) and {dirs} folder(s)."
        if skipped:
            detail += f" Skipped {len(skipped)} protected or unavailable path(s)."
        if failures:
            detail += f" {failures} item(s) were in use or could not be removed."

        results.append(
            {
                "id": candidate.get("id"),
                "title": candidate.get("title"),
                "category": candidate.get("category"),
                "risk": candidate.get("risk"),
                "status": status,
                "output": detail,
                "reclaimed_bytes": candidate_reclaimed,
                "reclaimed_human": _bytes_to_human(candidate_reclaimed),
                "skipped": skipped[:10],
            }
        )

    _update_memory_after_run(executed, reclaimed_total)
    return {
        "scan_id": scan_id,
        "ran_at": _now_iso(),
        "status": "completed" if reclaimed_total or results else "blocked",
        "results": results,
        "reclaimed_bytes": reclaimed_total,
        "reclaimed_human": _bytes_to_human(reclaimed_total),
        "message": f"Deep Clean recovered about {_bytes_to_human(reclaimed_total)}.",
        "drive": _drive_snapshot(drive_root),
    }


def deep_clean_memory() -> dict[str, Any]:
    return _load_memory()
