from __future__ import annotations

import ctypes
import hashlib
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlparse
from uuid import uuid4

import pefile

from runtime_paths import runtime_data_dir

POLICY_PATH = runtime_data_dir() / "download-automation.json"
AUTOMATION_ROOT = runtime_data_dir() / "guided-fix"
DEFAULT_POLICY = {
    "allow_remote_downloads": False,
    "trusted_domains": [],
    "max_version_attempts": 5,
    "scan_with_defender": True,
    "check_virustotal": False,
    "virustotal_api_key": "",
}
DLL_NAME_PATTERN = re.compile(r"([A-Za-z0-9_.-]+\.dll)", re.IGNORECASE)
PROCEDURE_ENTRY_POINT_PATTERN = re.compile(r"procedure entry point\s+([A-Za-z0-9_@$?]+)", re.IGNORECASE)
GENERIC_ENTRY_POINT_PATTERN = re.compile(r"entry point\s+([A-Za-z0-9_@$?]+)\s+(?:could not|was not)", re.IGNORECASE)
MILES_HINT_PATTERN = re.compile(r"\b(?:mss32|miles|_ail_|gta myriad|myriad island)\b", re.IGNORECASE)
ERROR_TITLE_SUFFIXES = ("entry point not found", "system error")
REMOTE_DOWNLOAD_EXTENSIONS = (".zip", ".dll", ".7z", ".cab")
REMOTE_DOWNLOAD_HINT_PATTERN = re.compile(r"\b(download|get file|get dll|zip|manual)\b", re.IGNORECASE)
ACTIVE_BROWSER_SESSIONS: dict[str, dict[str, Any]] = {}
_EXECUTABLE_HINT_CACHE: dict[str, str] = {}
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class _WindowBuffer:
    def __init__(self) -> None:
        self.titles: list[str] = []


def _normalize_domain(value: str) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if "://" in text:
        text = text.split("://", 1)[1]
    text = text.split("/", 1)[0].strip()
    if text.startswith("www."):
        text = text[4:]
    return text


def load_download_policy() -> dict[str, Any]:
    try:
        raw = POLICY_PATH.read_text(encoding="utf-8")
        parsed = json.loads(raw)
    except Exception:
        parsed = {}

    trusted_domains = parsed.get("trusted_domains", [])
    if not isinstance(trusted_domains, list):
        trusted_domains = []

    return {
        **DEFAULT_POLICY,
        **parsed,
        "trusted_domains": sorted(
            {
                domain
                for domain in (_normalize_domain(item) for item in trusted_domains)
                if domain
            }
        ),
        "max_version_attempts": max(1, min(5, int(parsed.get("max_version_attempts", DEFAULT_POLICY["max_version_attempts"]) or 5))),
        "allow_remote_downloads": bool(parsed.get("allow_remote_downloads", DEFAULT_POLICY["allow_remote_downloads"])),
        "scan_with_defender": bool(parsed.get("scan_with_defender", DEFAULT_POLICY["scan_with_defender"])),
        "check_virustotal": bool(parsed.get("check_virustotal", DEFAULT_POLICY["check_virustotal"])),
        "virustotal_api_key": str(parsed.get("virustotal_api_key") or "").strip(),
    }


def save_download_policy(next_policy: dict[str, Any]) -> dict[str, Any]:
    merged = {
        **load_download_policy(),
        **(next_policy or {}),
    }
    merged["trusted_domains"] = sorted(
        {
            domain
            for domain in (_normalize_domain(item) for item in merged.get("trusted_domains", []))
            if domain
        }
    )
    merged["max_version_attempts"] = max(1, min(5, int(merged.get("max_version_attempts", 5) or 5)))
    merged["allow_remote_downloads"] = bool(merged.get("allow_remote_downloads"))
    merged["scan_with_defender"] = bool(merged.get("scan_with_defender", True))
    merged["check_virustotal"] = bool(merged.get("check_virustotal"))
    merged["virustotal_api_key"] = str(merged.get("virustotal_api_key") or "").strip()
    POLICY_PATH.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return merged


def trusted_domain_allowed(hostname: str) -> bool:
    host = _normalize_domain(hostname)
    if not host:
        return False
    policy = load_download_policy()
    for allowed in set(policy.get("trusted_domains", [])):
        if host == allowed or host.endswith(f".{allowed}"):
            return True
    return False


def _downloads_dir() -> Path:
    return Path.home() / "Downloads"


def _preferred_executable_roots() -> list[Path]:
    home = Path.home()
    roots: list[Path] = []
    for candidate in [
        Path(r"D:\Softwares\Games"),
        Path(r"D:\Softwares"),
        Path(r"D:\Games"),
        home / "OneDrive" / "Desktop" / "Projects",
        home / "OneDrive" / "Desktop",
        home / "Desktop",
        home / "Downloads",
        home / "Documents",
        Path(r"C:\Program Files"),
        Path(r"C:\Program Files (x86)"),
    ]:
        try:
            if candidate.exists() and candidate not in roots:
                roots.append(candidate)
        except Exception:
            continue
    return roots


def _extract_candidate_executables(*values: str) -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue

        for match in re.findall(r"([A-Za-z0-9_ .-]+\.exe)", text, re.IGNORECASE):
            name = Path(match).name.strip()
            if not name:
                continue
            key = name.lower()
            if key not in seen:
                candidates.append(name)
                seen.add(key)

        cleaned = re.sub(r"[^A-Za-z0-9_. -]+", " ", text).strip()
        if cleaned and not cleaned.lower().endswith(".exe") and re.fullmatch(r"[A-Za-z0-9_. -]{2,120}", cleaned):
            name = f"{cleaned}.exe"
            key = name.lower()
            if key not in seen:
                candidates.append(name)
                seen.add(key)
    return candidates


def resolve_executable_from_hints(
    process_name: str = "",
    window_title: str = "",
    note: str = "",
) -> dict[str, str]:
    for value in (note, window_title):
        direct_match = re.search(r"([A-Za-z]:\\[^\r\n\"]+?\.exe)", str(value or ""), re.IGNORECASE)
        if direct_match:
            direct_path = Path(direct_match.group(1))
            if direct_path.exists():
                return {
                    "path": str(direct_path),
                    "source": "direct-text-path",
                    "candidate": direct_path.name,
                }

    candidates = _extract_candidate_executables(process_name, window_title, note)
    if not candidates:
        return {"path": "", "source": "", "candidate": ""}

    roots = _preferred_executable_roots()
    for candidate in candidates:
        cache_key = candidate.lower()
        cached_path = _EXECUTABLE_HINT_CACHE.get(cache_key, "")
        if cached_path and Path(cached_path).exists():
            return {
                "path": cached_path,
                "source": "executable-cache",
                "candidate": candidate,
            }

        for root in roots:
            try:
                for base, _dirs, files in os.walk(root):
                    if candidate in files:
                        resolved = str(Path(base) / candidate)
                        _EXECUTABLE_HINT_CACHE[cache_key] = resolved
                        return {
                            "path": resolved,
                            "source": f"filesystem-search:{root}",
                            "candidate": candidate,
                        }
            except Exception:
                continue

    return {
        "path": "",
        "source": "",
        "candidate": candidates[0],
    }


def _default_headers(referer: str = "") -> dict[str, str]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/135.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    if referer:
        headers["Referer"] = referer
    return headers


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _safe_stem(path: Path) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", path.stem).strip("._-") or "candidate"


def _workspace_dir(root: Path, label: str) -> Path:
    path = root / f"{int(time.time() * 1000)}-{os.getpid()}-{label}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _dedupe_text_items(values: list[str]) -> list[str]:
    results: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = str(item or "").strip()
        if not text:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        results.append(text)
    return results


def _looks_like_direct_download(url: str) -> bool:
    parsed = urlparse(str(url or ""))
    path_lower = parsed.path.lower()
    return any(path_lower.endswith(ext) for ext in REMOTE_DOWNLOAD_EXTENSIONS)


def _score_remote_link(url: str, text: str, dll_name: str) -> int:
    score = 0
    url_lower = str(url or "").lower()
    text_lower = str(text or "").lower()
    dll_stem = Path(dll_name).stem.lower()

    if dll_stem and dll_stem in url_lower:
        score += 45
    if dll_stem and dll_stem in text_lower:
        score += 35
    if _looks_like_direct_download(url_lower):
        score += 90
    if REMOTE_DOWNLOAD_HINT_PATTERN.search(text_lower) or REMOTE_DOWNLOAD_HINT_PATTERN.search(url_lower):
        score += 30
    if "/download/" in url_lower:
        score += 20
    if dll_stem and url_lower.endswith(f"/{dll_stem}.dll.html"):
        score += 55
    if "/search/" in url_lower:
        score -= 35
    if any(blocked in url_lower for blocked in ("/forum", "/search", "/contact", "/policy", "/terms", "/privacy")):
        score -= 50
    if any(blocked in text_lower for blocked in ("forum", "search", "privacy", "contact")):
        score -= 30

    return score


def _dll_files_version_bonus(dll_name: str, version: str) -> int:
    normalized_dll = Path(str(dll_name or "")).name.lower()
    normalized_version = str(version or "").strip().lower()
    if not normalized_version:
        return 0

    if normalized_dll == "mss32.dll":
        preferred_versions = [
            "6.0m",
            "6.0k",
            "6.1a",
            "6.0a",
            "6.5e",
            "6.6g",
            "7.0v",
            "7.0w",
            "7.1a",
            "7.2g",
            "7.2.2.0",
            "9.3a",
            "9.3e",
        ]
        if normalized_version in preferred_versions:
            return 220 - (preferred_versions.index(normalized_version) * 12)
        if normalized_version.startswith("6."):
            return 120
        if normalized_version.startswith("7."):
            return 80
        if normalized_version.startswith("9."):
            return 30

    return 0


def _version_sort_key(version: str) -> tuple[Any, ...]:
    normalized = str(version or "").strip().lower()
    if not normalized:
        return (1, ())

    parts: list[tuple[int, Any]] = []
    for chunk in re.findall(r"\d+|[a-z]+", normalized):
        if chunk.isdigit():
            parts.append((0, int(chunk)))
        else:
            parts.append((1, chunk))
    return (0, tuple(parts))


def _candidate_version(candidate: dict[str, Any]) -> str:
    metadata = candidate.get("metadata", {}) or {}
    return str(
        candidate.get("version")
        or metadata.get("file_version")
        or metadata.get("product_version")
        or ""
    ).strip()


def _candidate_source_mtime(candidate: dict[str, Any]) -> float:
    for key in ("source_path", "path", "candidate_path"):
        value = str(candidate.get(key) or "").strip()
        if not value:
            continue
        try:
            return Path(value).stat().st_mtime
        except OSError:
            continue
    return 0.0


def _candidate_base_order_key(candidate: dict[str, Any], dll_name: str = "") -> tuple[Any, ...]:
    metadata = candidate.get("metadata", {}) or {}
    version_key = _version_sort_key(_candidate_version(candidate))
    source_path = str(candidate.get("source_path") or candidate.get("path") or "").lower()
    source_size = int(candidate.get("source_size", 0) or candidate.get("size_bytes", 0) or 0)
    dll_bonus = _dll_files_version_bonus(dll_name, _candidate_version(candidate))
    return (
        0 if metadata.get("export_match") else 1,
        0 if metadata.get("preferred_export_match") else 1,
        0 if "mss32 (2)" in source_path else 1,
        -dll_bonus,
        source_size if source_size > 0 else 10**9,
        version_key,
        source_path,
    )


def _pick_oldest_candidate_index(candidates: list[dict[str, Any]], used_indexes: set[int]) -> int | None:
    remaining = [index for index in range(len(candidates)) if index not in used_indexes]
    if not remaining:
        return None

    with_versions = [index for index in remaining if _candidate_version(candidates[index])]
    if with_versions:
        return min(with_versions, key=lambda index: _version_sort_key(_candidate_version(candidates[index])))

    return min(remaining, key=lambda index: (_candidate_source_mtime(candidates[index]), index))


def _pick_latest_candidate_index(candidates: list[dict[str, Any]], used_indexes: set[int]) -> int | None:
    remaining = [index for index in range(len(candidates)) if index not in used_indexes]
    if not remaining:
        return None

    with_versions = [index for index in remaining if _candidate_version(candidates[index])]
    if with_versions:
        return max(with_versions, key=lambda index: _version_sort_key(_candidate_version(candidates[index])))

    return max(remaining, key=lambda index: (_candidate_source_mtime(candidates[index]), index))


def _llm_rank_candidate_versions(
    *,
    exe_path: str,
    issue_text: str,
    issue_explanation: str,
    dll_name: str,
    versions: list[str],
) -> list[str]:
    unique_versions = _dedupe_text_items(versions)
    if len(unique_versions) < 2:
        return []

    try:
        from assistant import (
            GEMINI_MODEL,
            OPENAI_MODEL,
            _get_gemini_client,
            _get_openai_client,
            _resolve_provider,
            genai_types,
        )
    except Exception:
        return []

    provider, status, _statuses = _resolve_provider("auto")
    if not status.get("available"):
        return []

    exe_name = Path(str(exe_path or "")).name or str(exe_path or "").strip()
    prompt = (
        "You are ranking DLL versions for Windows compatibility testing.\n"
        f"Executable: {exe_name}\n"
        f"DLL: {dll_name}\n"
        f"Issue text: {issue_text}\n"
        f"Issue explanation: {issue_explanation}\n"
        f"Available versions: {', '.join(unique_versions)}\n\n"
        "Return strict JSON with one key: preferred_versions. "
        "Order the versions from most likely to least likely to fix the issue. "
        "Prefer older middleware builds when the issue looks like an entry-point mismatch for an old game or mod."
    )

    def normalize_output(raw_text: str) -> list[str]:
        try:
            payload = json.loads(raw_text)
        except Exception:
            return []
        ordered = payload.get("preferred_versions", [])
        if not isinstance(ordered, list):
            return []
        return [str(item).strip() for item in ordered if str(item).strip() in unique_versions]

    try:
        if provider == "openai":
            client, _message = _get_openai_client()
            if client is None:
                return []
            response = client.responses.create(
                model=OPENAI_MODEL,
                input=prompt,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": "dll_version_ranker",
                        "schema": {
                            "type": "object",
                            "properties": {
                                "preferred_versions": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                }
                            },
                            "required": ["preferred_versions"],
                            "additionalProperties": False,
                        },
                    }
                },
            )
            return normalize_output(str(getattr(response, "output_text", "") or ""))

        client, _message = _get_gemini_client()
        if client is None:
            return []
        request_kwargs: dict[str, Any] = {
            "model": GEMINI_MODEL,
            "contents": prompt,
        }
        if genai_types is not None:
            request_kwargs["config"] = genai_types.GenerateContentConfig(
                response_mime_type="application/json",
            )
        response = client.models.generate_content(**request_kwargs)
        return normalize_output(str(getattr(response, "text", "") or ""))
    except Exception:
        return []


def _plan_candidate_attempt_order(
    *,
    candidates: list[dict[str, Any]],
    dll_name: str,
    exe_path: str,
    issue_text: str,
    issue_explanation: str,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if not candidates:
        return [], {"strategy": [], "llm_versions": []}

    sorted_candidates = sorted(candidates, key=lambda item: _candidate_base_order_key(item, dll_name))
    version_candidates = [
        candidate for candidate in sorted_candidates
        if _candidate_version(candidate)
    ]
    llm_versions = _llm_rank_candidate_versions(
        exe_path=exe_path,
        issue_text=issue_text,
        issue_explanation=issue_explanation,
        dll_name=dll_name,
        versions=[_candidate_version(candidate) for candidate in version_candidates],
    )

    indexed = list(sorted_candidates)
    ordered_indexes: list[int] = []
    used_indexes: set[int] = set()
    strategy: list[str] = []

    if llm_versions:
        for version in llm_versions:
            match_index = next(
                (
                    index
                    for index, candidate in enumerate(indexed)
                    if index not in used_indexes and _candidate_version(candidate).lower() == version.lower()
                ),
                None,
            )
            if match_index is not None:
                ordered_indexes.append(match_index)
                used_indexes.add(match_index)
                strategy.append(f"llm:{version}")
                break

    if not ordered_indexes:
        ordered_indexes.append(0)
        used_indexes.add(0)
        strategy.append("heuristic-best")

    oldest_index = _pick_oldest_candidate_index(indexed, used_indexes)
    if oldest_index is not None:
        ordered_indexes.append(oldest_index)
        used_indexes.add(oldest_index)
        strategy.append(f"oldest:{_candidate_version(indexed[oldest_index]) or 'source-age'}")

    latest_index = _pick_latest_candidate_index(indexed, used_indexes)
    if latest_index is not None:
        ordered_indexes.append(latest_index)
        used_indexes.add(latest_index)
        strategy.append(f"latest:{_candidate_version(indexed[latest_index]) or 'source-age'}")

    if llm_versions:
        for version in llm_versions:
            match_index = next(
                (
                    index
                    for index, candidate in enumerate(indexed)
                    if index not in used_indexes and _candidate_version(candidate).lower() == version.lower()
                ),
                None,
            )
            if match_index is not None:
                ordered_indexes.append(match_index)
                used_indexes.add(match_index)
                strategy.append(f"llm-next:{version}")

    for index, _candidate in enumerate(indexed):
        if index in used_indexes:
            continue
        ordered_indexes.append(index)
        used_indexes.add(index)
        strategy.append(f"heuristic-next:{_candidate_version(indexed[index]) or Path(str(indexed[index].get('source_path') or indexed[index].get('path') or '')).name}")

    return [indexed[index] for index in ordered_indexes], {
        "strategy": strategy,
        "llm_versions": llm_versions,
    }


def _is_dll_files_detail_page(base_url: str, dll_name: str) -> bool:
    parsed = urlparse(str(base_url or ""))
    host = _normalize_domain(parsed.hostname or "")
    if not host.endswith("dll-files.com"):
        return False

    path = parsed.path.lower()
    normalized_dll = Path(str(dll_name or "")).name.lower()
    return bool(normalized_dll and path.endswith(f"/{normalized_dll}.html") and "/download/" not in path)


def _extract_dll_files_detail_links(html: str, base_url: str, dll_name: str) -> list[dict[str, Any]]:
    normalized_dll = Path(str(dll_name or "")).name.lower()
    if not normalized_dll:
        return []

    pattern = re.compile(
        rf"""
        <div\s+class="right-pane">\s*
        <p>(?P<version>[^<]+)</p>
        .*?
        <div\s+class="download-pane">
        .*?
        <a\s+href="(?P<href>/download/[^"]+/{re.escape(normalized_dll)}\.html[^"]*)"
        """,
        re.IGNORECASE | re.DOTALL | re.VERBOSE,
    )

    links: list[dict[str, Any]] = []
    for match in pattern.finditer(html or ""):
        version = re.sub(r"\s+", " ", match.group("version")).strip()
        href = urljoin(base_url, html_lib.unescape(match.group("href").strip()))
        if not href.startswith(("http://", "https://")):
            continue
        text = f"Download {normalized_dll} version {version}".strip()
        score = _score_remote_link(href, text, normalized_dll) + _dll_files_version_bonus(normalized_dll, version)
        links.append({
            "url": href,
            "text": text,
            "score": score,
            "version": version,
            "source": "dll-files-detail",
        })

    links.sort(key=lambda item: (-int(item["score"]), item["url"]))
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in links:
        key = item["url"].lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _clean_browser_url(url: str) -> str:
    parsed = urlparse(str(url or "").strip())
    if not parsed.scheme:
        return str(url or "").strip()
    return parsed._replace(fragment="").geturl()


def _download_suffix(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(".crdownload"):
        return ".crdownload"
    return path.suffix.lower()


def _matching_download_files(search_dirs: list[Path], dll_name: str, started_at: float) -> tuple[list[Path], list[Path]]:
    dll_stem = Path(str(dll_name or "")).stem.lower()
    complete: list[Path] = []
    partial: list[Path] = []
    seen: set[str] = set()

    for directory in search_dirs:
        if not directory.exists():
            continue
        for candidate in directory.glob(f"{dll_stem}*"):
            if not candidate.is_file():
                continue
            key = str(candidate.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            try:
                modified_at = candidate.stat().st_mtime
            except OSError:
                continue
            if modified_at + 2 < started_at:
                continue

            suffix = _download_suffix(candidate)
            if suffix == ".crdownload":
                partial.append(candidate)
                continue
            if suffix in REMOTE_DOWNLOAD_EXTENSIONS:
                complete.append(candidate)

    complete.sort(key=lambda item: item.stat().st_mtime, reverse=True)
    partial.sort(key=lambda item: item.stat().st_mtime, reverse=True)
    return complete, partial


def _wait_for_download_completion(
    *,
    dll_name: str,
    search_dirs: list[Path],
    started_at: float,
    timeout_seconds: float = 30.0,
) -> Path | None:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        complete, partial = _matching_download_files(search_dirs, dll_name, started_at)
        if complete and not partial:
            return complete[0]
        time.sleep(1.0)

    complete, _ = _matching_download_files(search_dirs, dll_name, started_at)
    return complete[0] if complete else None


def _preferred_duplicate_keep_key(path: Path) -> tuple[Any, ...]:
    name = path.name.lower()
    duplicate_marker = bool(re.search(r"\(\d+\)", name))
    is_user_download = 0 if str(path).lower().startswith(str(_downloads_dir()).lower()) else 1
    try:
        modified_at = path.stat().st_mtime
    except OSError:
        modified_at = time.time()
    return (
        is_user_download,
        duplicate_marker,
        modified_at,
        len(name),
        name,
    )


def _dedupe_matching_downloads(
    *,
    dll_name: str,
    preferred_paths: list[Path] | None = None,
    extra_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    dll_stem = Path(str(dll_name or "")).stem.lower()
    if not dll_stem:
        return {"kept_paths": [], "removed_paths": []}

    candidate_dirs = [_downloads_dir(), *(extra_dirs or [])]
    candidates: list[Path] = []
    seen: set[str] = set()
    for directory in candidate_dirs:
        if not directory.exists():
            continue
        for path in directory.glob(f"{dll_stem}*"):
            if not path.is_file():
                continue
            if _download_suffix(path) not in REMOTE_DOWNLOAD_EXTENSIONS:
                continue
            key = str(path.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            candidates.append(path)

    preferred_lookup = {str(path.resolve()).lower() for path in (preferred_paths or []) if path.exists()}
    grouped: dict[str, list[Path]] = {}
    for candidate in candidates:
        try:
            digest = _sha256(candidate)
        except Exception:
            continue
        grouped.setdefault(digest, []).append(candidate)

    kept_paths: list[str] = []
    removed_paths: list[str] = []
    for paths in grouped.values():
        if len(paths) == 1:
            kept_paths.append(str(paths[0]))
            continue

        def keep_sort_key(path: Path) -> tuple[Any, ...]:
            preferred_rank = 0 if str(path.resolve()).lower() in preferred_lookup else 1
            return (preferred_rank, *_preferred_duplicate_keep_key(path))

        ordered = sorted(paths, key=keep_sort_key)
        keeper = ordered[0]
        kept_paths.append(str(keeper))
        for duplicate in ordered[1:]:
            try:
                duplicate.unlink()
                removed_paths.append(str(duplicate))
            except OSError:
                continue

    return {
        "kept_paths": kept_paths,
        "removed_paths": removed_paths,
    }


def _extract_links_from_html(html: str, base_url: str, dll_name: str) -> list[dict[str, Any]]:
    links: list[dict[str, Any]] = []
    if _is_dll_files_detail_page(base_url, dll_name):
        links.extend(_extract_dll_files_detail_links(html, base_url, dll_name))

    for match in re.finditer(r"<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", html or "", re.IGNORECASE | re.DOTALL):
        href = urljoin(base_url, html_lib.unescape(match.group(1).strip()))
        if not href.startswith(("http://", "https://")):
            continue
        inner_html = re.sub(r"<[^>]+>", " ", match.group(2))
        inner_html = html_lib.unescape(inner_html)
        text = re.sub(r"\s+", " ", inner_html).strip()
        score = _score_remote_link(href, text, dll_name)
        if score <= 0:
            continue
        links.append({
            "url": href,
            "text": text or href,
            "score": score,
            "source": "html",
        })

    links.sort(key=lambda item: (-int(item["score"]), item["url"]))
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in links:
        key = item["url"].lower()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _fetch_html(url: str, referer: str = "") -> str:
    request = urllib.request.Request(url, headers=_default_headers(referer))
    with urllib.request.urlopen(request, timeout=45) as response:
        content_type = (response.headers.get("Content-Type") or "").lower()
        if "html" not in content_type:
            return ""
        return response.read().decode("utf-8", "ignore")


def _build_chrome_driver(workspace: Path, *, visible: bool) -> tuple[Any, Any]:
    try:
        from selenium import webdriver
        from selenium.webdriver.common.by import By
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from webdriver_manager.chrome import ChromeDriverManager
    except Exception as exc:
        raise RuntimeError(f"Selenium browser automation is not installed yet: {exc}") from exc

    workspace.mkdir(parents=True, exist_ok=True)
    options = Options()
    options.add_argument("--window-size=1440,1024")
    options.add_argument("--disable-search-engine-choice-screen")
    options.add_argument("--no-first-run")
    options.add_argument("--no-default-browser-check")
    options.add_argument("--disable-popup-blocking")
    if visible:
        options.add_argument("--start-maximized")
    if not visible:
        options.add_argument("--headless=new")
    options.add_experimental_option("prefs", {
        "download.default_directory": str(workspace),
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "profile.default_content_setting_values.automatic_downloads": 1,
    })
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    if visible:
        try:
            driver.maximize_window()
        except Exception:
            pass
    return driver, By


def _collect_links_with_selenium(start_url: str, dll_name: str, workspace: Path) -> dict[str, Any]:
    try:
        driver, By = _build_chrome_driver(workspace, visible=False)
    except Exception as exc:
        return {
            "status": "unavailable",
            "message": str(exc),
            "links": [],
            "title": "",
        }

    try:
        driver.set_page_load_timeout(45)
        driver.get(start_url)
        time.sleep(2.2)

        links: list[dict[str, Any]] = []
        for element in driver.find_elements(By.CSS_SELECTOR, "a, button"):
            try:
                text = str(element.text or "").strip()
                href = (
                    element.get_attribute("href")
                    or element.get_attribute("data-href")
                    or element.get_attribute("data-url")
                    or ""
                ).strip()
            except Exception:
                continue

            if not href:
                continue
            href = urljoin(driver.current_url, href)
            if not href.startswith(("http://", "https://")):
                continue

            score = _score_remote_link(href, text, dll_name)
            if score <= 0:
                continue
            links.append({
                "url": href,
                "text": text or href,
                "score": score,
                "source": "selenium",
            })

        html_links = _extract_links_from_html(driver.page_source, driver.current_url, dll_name)
        combined = links + html_links
        combined.sort(key=lambda item: (-int(item["score"]), item["url"]))

        unique: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in combined:
            key = item["url"].lower()
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)

        return {
            "status": "completed",
            "message": "Selenium inspected the trusted page and collected candidate download links.",
            "links": unique,
            "title": str(driver.title or "").strip(),
        }
    except Exception as exc:
        return {
            "status": "error",
            "message": str(exc),
            "links": [],
            "title": "",
        }
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass


def _best_source_url(source_urls: list[str], dll_name: str) -> str:
    urls = _expand_remote_sources(source_urls, dll_name)
    if not urls:
        return ""

    dll_stem = Path(dll_name).stem.lower()

    def score(url: str) -> tuple[int, int, int, str]:
        lowered = _clean_browser_url(url).lower()
        return (
            0 if dll_stem and lowered.endswith(f"/{dll_stem}.dll.html") else 1,
            0 if _looks_like_direct_download(lowered) else 1,
            1 if "/search/" in lowered else 0,
            lowered,
        )

    return sorted(urls, key=score)[0]


def _prune_browser_sessions(max_sessions: int = 3, max_age_seconds: int = 3600) -> None:
    now = time.time()
    expired_ids = [
        session_id
        for session_id, metadata in ACTIVE_BROWSER_SESSIONS.items()
        if now - float(metadata.get("started_at", now)) > max_age_seconds
    ]
    for session_id in expired_ids:
        close_remote_browser_session(session_id)

    if len(ACTIVE_BROWSER_SESSIONS) <= max_sessions:
        return

    extra_sessions = sorted(
        ACTIVE_BROWSER_SESSIONS.items(),
        key=lambda item: float(item[1].get("started_at", 0)),
    )[: max(0, len(ACTIVE_BROWSER_SESSIONS) - max_sessions)]
    for session_id, _ in extra_sessions:
        close_remote_browser_session(session_id)


def open_remote_download_browser(
    *,
    source_url: str,
    issue_text: str = "",
    issue_explanation: str = "",
    dll_name: str = "",
) -> dict[str, Any]:
    policy = load_download_policy()
    if not policy.get("allow_remote_downloads", False):
        raise PermissionError("Remote guided downloads are disabled in settings.")

    clues = _parse_issue_clues(issue_text, issue_explanation, dll_name)
    resolved_dll_name = clues["dll_name"] or Path(str(dll_name or "")).name
    if not resolved_dll_name:
        raise RuntimeError("The analyzer could not determine which DLL should be opened in the browser yet.")

    target_url = _clean_browser_url(_best_source_url([source_url], resolved_dll_name) or str(source_url or "").strip())
    if not target_url:
        raise FileNotFoundError("No trusted remote source URL was provided.")

    host = urlparse(target_url).hostname or ""
    if not trusted_domain_allowed(host):
        raise PermissionError("This source is not trusted yet in download automation settings.")

    session_root = AUTOMATION_ROOT / "browser-sessions"
    session_root.mkdir(parents=True, exist_ok=True)
    workspace = _workspace_dir(session_root, _safe_stem(Path(resolved_dll_name)))
    downloads_dir = workspace / "downloads"
    _prune_browser_sessions()

    driver = None
    try:
        driver, By = _build_chrome_driver(downloads_dir, visible=True)
        driver.set_page_load_timeout(60)
        driver.get(target_url)
        time.sleep(2.5)

        page_title = str(driver.title or "").strip()
        current_url = _clean_browser_url(str(driver.current_url or target_url).strip())
        chosen_version = ""
        candidate_page_url = ""
        download_url = ""
        clicked_download = False
        completed_download_path = ""
        duplicates_removed: list[str] = []
        browser_closed = False

        candidate_links = _extract_links_from_html(driver.page_source, current_url, resolved_dll_name)
        detail_candidates = [item for item in candidate_links if "/download/" in str(item.get("url", "")).lower()]
        direct_candidates = [item for item in candidate_links if _looks_like_direct_download(item.get("url", ""))]

        if detail_candidates:
            best_detail = detail_candidates[0]
            candidate_page_url = _clean_browser_url(str(best_detail.get("url") or "").strip())
            chosen_version = str(best_detail.get("version") or "").strip()
            if candidate_page_url:
                driver.get(candidate_page_url)
                time.sleep(2.5)
                current_url = _clean_browser_url(str(driver.current_url or candidate_page_url).strip())
                page_title = str(driver.title or "").strip()
                download_candidates = _extract_links_from_html(driver.page_source, current_url, resolved_dll_name)
                direct_candidates = [item for item in download_candidates if _looks_like_direct_download(item.get("url", ""))]

        if direct_candidates:
            download_url = _clean_browser_url(str(direct_candidates[0].get("url") or "").strip())
            if download_url:
                download_started_at = time.time()
                driver.get(download_url)
                time.sleep(2.5)
                clicked_download = True
                completed_download = _wait_for_download_completion(
                    dll_name=resolved_dll_name,
                    search_dirs=[downloads_dir, _downloads_dir()],
                    started_at=download_started_at,
                    timeout_seconds=35.0,
                )
                if completed_download is not None:
                    try:
                        completed_download_hash = _sha256(completed_download)
                    except Exception:
                        completed_download_hash = ""
                    dedupe_result = _dedupe_matching_downloads(
                        dll_name=resolved_dll_name,
                        extra_dirs=[downloads_dir],
                    )
                    if completed_download_hash:
                        canonical_lookup = {
                            _sha256(Path(path)): path
                            for path in dedupe_result.get("kept_paths", [])
                            if Path(path).exists()
                        }
                        completed_download_path = canonical_lookup.get(completed_download_hash, str(completed_download))
                    else:
                        completed_download_path = str(completed_download)
                    duplicates_removed = dedupe_result.get("removed_paths", [])
                    try:
                        driver.quit()
                    except Exception:
                        pass
                    driver = None
                    browser_closed = True
        else:
            for element in driver.find_elements(By.CSS_SELECTOR, "a, button"):
                try:
                    text = str(element.text or "").strip()
                    href = (
                        element.get_attribute("href")
                        or element.get_attribute("data-href")
                        or element.get_attribute("data-url")
                        or ""
                    ).strip()
                    href = _clean_browser_url(urljoin(driver.current_url, href)) if href else ""
                except Exception:
                    continue

                if not _looks_like_direct_download(href):
                    continue
                if _score_remote_link(href, text, resolved_dll_name) <= 0:
                    continue
                try:
                    element.click()
                    time.sleep(2.5)
                    clicked_download = True
                    download_url = href
                    break
                except Exception:
                    continue

        session_id = ""
        if driver is not None:
            session_id = uuid4().hex[:10]
            ACTIVE_BROWSER_SESSIONS[session_id] = {
                "driver": driver,
                "started_at": time.time(),
                "workspace": str(workspace),
                "downloads_dir": str(downloads_dir),
                "opened_url": target_url,
                "candidate_page_url": candidate_page_url,
                "download_url": download_url,
                "dll_name": resolved_dll_name,
                "selected_version": chosen_version,
            }

        return {
            "status": "launched",
            "session_id": session_id,
            "dll_name": resolved_dll_name,
            "opened_url": target_url,
            "candidate_page_url": candidate_page_url,
            "page_title": page_title,
            "current_url": _clean_browser_url(str(driver.current_url if driver is not None else current_url).strip()),
            "selected_version": chosen_version,
            "download_url": download_url,
            "downloads_dir": str(downloads_dir),
            "downloaded_path": completed_download_path,
            "duplicates_removed": duplicates_removed,
            "browser_closed": browser_closed,
            "auto_download_started": clicked_download,
            "message": (
                "Visible Selenium browser opened, selected the best matching DLL version page, finished the download, and closed itself."
                if browser_closed and completed_download_path
                else "Visible Selenium browser opened, selected the best matching DLL version page, and attempted to start the download."
                if clicked_download
                else "Visible Selenium browser opened on the best matching DLL version page. If the site or Chrome asks for confirmation, keep the browser open and continue there."
            ),
        }
    except Exception:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
        raise


def close_remote_browser_session(session_id: str) -> dict[str, Any]:
    normalized_id = str(session_id or "").strip()
    if not normalized_id:
        raise FileNotFoundError("No remote browser session id was provided.")

    session = ACTIVE_BROWSER_SESSIONS.pop(normalized_id, None)
    if session is None:
        raise FileNotFoundError("The remote browser session was not found.")

    driver = session.get("driver")
    if driver is not None:
        try:
            driver.quit()
        except Exception:
            pass

    return {
        "closed": True,
        "session_id": normalized_id,
        "downloads_dir": session.get("downloads_dir", ""),
    }


def _collect_remote_download_links(start_url: str, dll_name: str, workspace: Path) -> dict[str, Any]:
    try:
        html = _fetch_html(start_url)
        links = _extract_links_from_html(html, start_url, dll_name)
        if links:
            return {
                "status": "completed",
                "message": "HTTP link discovery collected candidate download links.",
                "links": links,
                "title": "",
            }
    except Exception as exc:
        html_error = str(exc)
    else:
        html_error = ""

    selenium_result = _collect_links_with_selenium(start_url, dll_name, workspace)
    if selenium_result.get("links"):
        return selenium_result

    return {
        "status": "error",
        "message": selenium_result.get("message") or html_error or "No candidate download links were found.",
        "links": [],
        "title": "",
    }


def _discover_downloadable_urls(start_url: str, dll_name: str, workspace: Path, max_links: int = 12) -> dict[str, Any]:
    visited: set[str] = set()
    queue: list[tuple[str, str, int, int, str]] = [(start_url, "", 0, 0, "")]
    downloads: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []

    while queue and len(downloads) < max_links:
        current_url, referer, depth, inherited_score, inherited_version = queue.pop(0)
        normalized = current_url.lower()
        if normalized in visited:
            continue
        visited.add(normalized)

        if _looks_like_direct_download(current_url):
            downloads.append({
                "download_url": current_url,
                "source_page": referer or start_url,
                "score": _score_remote_link(current_url, current_url, dll_name) + inherited_score,
                "via": "direct",
                "version": inherited_version,
            })
            continue

        link_result = _collect_remote_download_links(current_url, dll_name, workspace)
        steps.append({
            "page": current_url,
            "status": link_result.get("status"),
            "message": link_result.get("message", ""),
            "title": link_result.get("title", ""),
        })

        for candidate in link_result.get("links", []):
            candidate_url = str(candidate.get("url") or "").strip()
            if not candidate_url or candidate_url.lower() in visited:
                continue
            candidate_score = int(candidate.get("score", 0) or 0)
            candidate_version = str(candidate.get("version") or inherited_version or "").strip()
            if _looks_like_direct_download(candidate_url):
                downloads.append({
                    "download_url": candidate_url,
                    "source_page": current_url,
                    "score": candidate_score + inherited_score,
                    "via": candidate.get("source", "html"),
                    "version": candidate_version,
                })
                if len(downloads) >= max_links:
                    break
                continue
            if depth < 1 and trusted_domain_allowed(urlparse(candidate_url).hostname or ""):
                queue.append((candidate_url, current_url, depth + 1, candidate_score + inherited_score, candidate_version))

    downloads.sort(key=lambda item: (-int(item["score"]), item["download_url"]))
    unique_downloads: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in downloads:
        key = item["download_url"].lower()
        if key in seen:
            continue
        seen.add(key)
        unique_downloads.append(item)

    return {
        "downloads": unique_downloads[:max_links],
        "steps": steps,
    }


def _expand_remote_sources(source_urls: list[str], dll_name: str) -> list[str]:
    expanded = list(source_urls or [])
    if not dll_name:
        return _dedupe_text_items(expanded)

    detail_url = f"https://www.dll-files.com/{dll_name}.html"
    search_url = f"https://www.dll-files.com/search/?q={quote(dll_name)}"

    for source_url in list(expanded):
        host = _normalize_domain(urlparse(source_url).hostname or "")
        source_lower = source_url.lower()
        if host.endswith("dll-files.com"):
            expanded.append(detail_url)
            if "/search/" not in source_lower:
                expanded.append(search_url)

    return _dedupe_text_items(expanded)


def _filename_from_response(response: Any, url: str) -> str:
    content_disposition = str(response.headers.get("Content-Disposition") or "")
    match = re.search(r'filename\*?=(?:UTF-8\'\')?\"?([^\";]+)\"?', content_disposition, re.IGNORECASE)
    if match:
        return Path(match.group(1)).name
    path_name = Path(urlparse(url).path).name
    return path_name or "download.bin"


def _download_candidate_file(download_url: str, destination_dir: Path, referer: str = "") -> dict[str, Any]:
    destination_dir.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(download_url, headers=_default_headers(referer))
    with urllib.request.urlopen(request, timeout=60) as response:
        final_url = response.geturl()
        content_type = str(response.headers.get("Content-Type") or "")
        filename = _filename_from_response(response, final_url)
        target_path = destination_dir / filename
        with target_path.open("wb") as handle:
            shutil.copyfileobj(response, handle)

    if "html" in content_type.lower():
        raise RuntimeError(f"{download_url} resolved to an HTML page instead of a downloadable file.")

    return {
        "path": str(target_path),
        "final_url": final_url,
        "content_type": content_type,
        "size_bytes": target_path.stat().st_size if target_path.exists() else 0,
    }


def _parse_issue_clues(issue_text: str, issue_explanation: str = "", dll_name: str = "") -> dict[str, str]:
    if dll_name:
        normalized_dll_name = Path(str(dll_name)).name
    else:
        dll_match = DLL_NAME_PATTERN.search(f"{issue_text}\n{issue_explanation}")
        normalized_dll_name = dll_match.group(1) if dll_match else ""

    if not normalized_dll_name and MILES_HINT_PATTERN.search(f"{issue_text}\n{issue_explanation}"):
        normalized_dll_name = "mss32.dll"

    export_match = PROCEDURE_ENTRY_POINT_PATTERN.search(issue_text or "") or GENERIC_ENTRY_POINT_PATTERN.search(issue_text or "")
    expected_export = export_match.group(1) if export_match else ""
    preferred_export = ""
    normalized_context = f"{issue_text}\n{issue_explanation}"
    if not expected_export and normalized_dll_name.lower() == "mss32.dll" and MILES_HINT_PATTERN.search(normalized_context):
        preferred_export = "_AIL_set_stream_volume@8"

    return {
        "dll_name": normalized_dll_name,
        "expected_export": expected_export,
        "preferred_export": preferred_export,
    }


def _discover_candidate_sources(dll_name: str, candidate_paths: list[str] | None = None) -> list[Path]:
    provided_paths = [Path(str(item)).expanduser() for item in (candidate_paths or []) if str(item).strip()]
    results: list[Path] = []
    seen: set[str] = set()

    for candidate in provided_paths:
        if candidate.exists():
            key = str(candidate.resolve()).lower()
            if key not in seen:
                results.append(candidate)
                seen.add(key)

    if results:
        return results

    downloads_dir = _downloads_dir()
    if not downloads_dir.exists():
        return results

    stem = Path(dll_name).stem.lower()
    patterns = [f"{stem}*.zip", f"{stem}*.dll"]
    for pattern in patterns:
        for candidate in sorted(downloads_dir.glob(pattern)):
            key = str(candidate.resolve()).lower()
            if key in seen:
                continue
            results.append(candidate)
            seen.add(key)

    return results


def _extract_candidate(source_path: Path, dll_name: str, destination_dir: Path) -> Path:
    destination_dir.mkdir(parents=True, exist_ok=True)
    dll_name_lower = dll_name.lower()

    if source_path.suffix.lower() == ".zip":
        with zipfile.ZipFile(source_path, "r") as archive:
            for entry in archive.infolist():
                if Path(entry.filename).name.lower() != dll_name_lower:
                    continue
                target_path = destination_dir / dll_name
                with archive.open(entry, "r") as source_handle, target_path.open("wb") as target_handle:
                    shutil.copyfileobj(source_handle, target_handle)
                return target_path
        raise FileNotFoundError(f"{dll_name} was not found inside {source_path.name}")

    if source_path.suffix.lower() == ".dll" and source_path.name.lower() == dll_name_lower:
        target_path = destination_dir / dll_name
        shutil.copy2(source_path, target_path)
        return target_path

    raise FileNotFoundError(f"{source_path.name} does not contain a usable {dll_name}")


def _extract_version_info(pe: pefile.PE) -> dict[str, str]:
    info: dict[str, str] = {}
    file_info = getattr(pe, "FileInfo", []) or []
    for block in file_info:
        key = getattr(block, "Key", b"")
        if key == b"StringFileInfo":
            for string_table in getattr(block, "StringTable", []) or []:
                entries = getattr(string_table, "entries", {}) or {}
                for raw_key, raw_value in entries.items():
                    decoded_key = raw_key.decode("utf-8", "ignore") if isinstance(raw_key, bytes) else str(raw_key)
                    decoded_value = raw_value.decode("utf-8", "ignore") if isinstance(raw_value, bytes) else str(raw_value)
                    info[decoded_key] = decoded_value
    return info


def _inspect_dll(path: Path, expected_export: str = "", preferred_export: str = "") -> dict[str, Any]:
    pe = pefile.PE(str(path), fast_load=False)
    try:
        string_info = _extract_version_info(pe)
        exports: list[str] = []
        if hasattr(pe, "DIRECTORY_ENTRY_EXPORT"):
            for symbol in getattr(pe.DIRECTORY_ENTRY_EXPORT, "symbols", []) or []:
                if symbol.name:
                    try:
                        exports.append(symbol.name.decode("utf-8", "ignore"))
                    except Exception:
                        continue

        expected_export_lower = expected_export.lower()
        export_match = False
        if expected_export_lower:
            normalized_exports = {
                export.lower()
                for export in exports
                if export
            }
            export_match = (
                expected_export_lower in normalized_exports
                or expected_export_lower.lstrip("_") in {value.lstrip("_") for value in normalized_exports}
            )

        preferred_export_lower = preferred_export.lower()
        preferred_export_match = False
        if preferred_export_lower:
            normalized_exports = {
                export.lower()
                for export in exports
                if export
            }
            preferred_export_match = (
                preferred_export_lower in normalized_exports
                or preferred_export_lower.lstrip("_") in {value.lstrip("_") for value in normalized_exports}
            )

        return {
            "file_version": string_info.get("FileVersion", ""),
            "product_version": string_info.get("ProductVersion", ""),
            "description": string_info.get("FileDescription", ""),
            "company": string_info.get("CompanyName", ""),
            "export_count": len(exports),
            "export_match": export_match,
            "preferred_export_match": preferred_export_match,
            "exports_preview": exports[:24],
        }
    finally:
        pe.close()


def _defender_scan(path: Path) -> dict[str, Any]:
    escaped_path = str(path).replace("'", "''")
    script = (
        "$ErrorActionPreference='Stop';"
        "if (Get-Command Start-MpScan -ErrorAction SilentlyContinue) {"
        f"  Start-MpScan -ScanType CustomScan -ScanPath '{escaped_path}' | Out-Null;"
        "  Write-Output 'completed';"
        "} else {"
        "  Write-Output 'unavailable';"
        "}"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except Exception as exc:
        return {"status": "error", "message": str(exc)}

    output = (result.stdout or result.stderr or "").strip()
    if "completed" in output.lower():
        return {"status": "completed", "message": "Windows Defender custom scan completed for the candidate file."}
    if "unavailable" in output.lower():
        return {"status": "unavailable", "message": "Windows Defender scanning commands are not available in this environment."}
    if result.returncode == 0:
        return {"status": "completed", "message": output or "Windows Defender scan completed."}
    return {"status": "error", "message": output or "Windows Defender scan could not be completed."}


def _stop_processes_for_executable(exe_path: Path) -> dict[str, Any]:
    try:
        resolved_path = str(exe_path.resolve())
    except Exception:
        resolved_path = str(exe_path)
    exe_name = exe_path.name
    escaped_path = resolved_path.replace("'", "''")
    escaped_name = exe_name.replace("'", "''")
    script = (
        "$ErrorActionPreference='SilentlyContinue';"
        f"$targetPath='{escaped_path}';"
        f"$targetName='{escaped_name}';"
        "$killed=@();"
        "$procs=Get-CimInstance Win32_Process | Where-Object {"
        " (($_.ExecutablePath) -and ($_.ExecutablePath -ieq $targetPath)) -or"
        " (($_.Name) -and ($_.Name -ieq $targetName))"
        "};"
        "foreach($proc in $procs){"
        " try { Stop-Process -Id $proc.ProcessId -Force -ErrorAction Stop; $killed += [string]$proc.ProcessId } catch {}"
        "};"
        "Start-Sleep -Milliseconds 700;"
        "@{ killed = $killed; count = $killed.Count } | ConvertTo-Json -Compress"
    )
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except Exception as exc:
        return {"status": "error", "message": str(exc), "killed_pids": []}

    payload = (result.stdout or result.stderr or "").strip()
    if not payload:
        return {"status": "completed", "message": "No running process needed to be closed before DLL deployment.", "killed_pids": []}
    try:
        parsed = json.loads(payload)
    except Exception:
        return {"status": "completed" if result.returncode == 0 else "error", "message": payload, "killed_pids": []}

    killed_pids = [str(item).strip() for item in (parsed.get("killed") or []) if str(item).strip()]
    if killed_pids:
        return {
            "status": "completed",
            "message": "Closed the running target process before swapping DLL candidates.",
            "killed_pids": killed_pids,
        }
    return {
        "status": "completed",
        "message": "No running target process needed to be closed before DLL deployment.",
        "killed_pids": [],
    }


def _copy2_with_retry(source_path: Path, destination_path: Path, retries: int = 6, delay_seconds: float = 0.45) -> None:
    last_error: Exception | None = None
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(retries):
        try:
            shutil.copy2(source_path, destination_path)
            return
        except OSError as exc:
            last_error = exc
            if getattr(exc, "winerror", None) not in (5, 32):
                raise
            time.sleep(delay_seconds * (attempt + 1))
    if last_error is not None:
        raise last_error


def _can_open_file(path: Path, *, write: bool) -> bool:
    if not path.exists():
        return True
    desired_access = 0x80000000
    if write:
        desired_access |= 0x40000000
    share_mode = 0
    creation_disposition = 3
    flags = 0x80
    handle = ctypes.windll.kernel32.CreateFileW(
        str(path),
        desired_access,
        share_mode,
        None,
        creation_disposition,
        flags,
        None,
    )
    if handle == INVALID_HANDLE_VALUE:
        return False
    ctypes.windll.kernel32.CloseHandle(handle)
    return True


def _wait_for_file_access(path: Path, *, write: bool, timeout_seconds: float = 30.0, poll_seconds: float = 0.75) -> bool:
    deadline = time.time() + max(1.0, timeout_seconds)
    while time.time() < deadline:
        if _can_open_file(path, write=write):
            return True
        time.sleep(max(0.1, poll_seconds))
    return _can_open_file(path, write=write)


def _copy_for_guided_fix(
    source_path: Path,
    destination_path: Path,
    *,
    operation: str,
    cleanup_result: dict[str, Any] | None = None,
    exclusive_target: bool = False,
) -> None:
    try:
        if not _wait_for_file_access(source_path, write=False):
            raise RuntimeError(f"{operation} is waiting on the source file '{source_path}', but Windows kept it locked too long.")
        if destination_path.exists() and not _wait_for_file_access(destination_path, write=True):
            raise RuntimeError(f"{operation} is waiting on the target file '{destination_path}', but Windows kept it locked too long.")
        if exclusive_target:
            _copy_with_exclusive_target_lock(source_path, destination_path)
        else:
            _copy2_with_retry(source_path, destination_path)
    except OSError as exc:
        cleanup_summary = ""
        if cleanup_result:
            killed_pids = cleanup_result.get("killed_pids") or []
            cleanup_summary = f" Cleanup status: {cleanup_result.get('status', 'unknown')}; killed: {', '.join(str(item) for item in killed_pids) or 'none'}."
        raise RuntimeError(
            f"{operation} failed while copying '{source_path}' to '{destination_path}': {exc}.{cleanup_summary}"
        ) from exc


def _copy_with_exclusive_target_lock(source_path: Path, destination_path: Path, retries: int = 10, delay_seconds: float = 0.65) -> None:
    last_error: Exception | None = None
    destination_path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(retries):
        try:
            if destination_path.exists():
                if not _wait_for_file_access(destination_path, write=True, timeout_seconds=5.0, poll_seconds=0.5):
                    raise OSError(32, os.strerror(32), str(destination_path))
                destination_path.unlink()
            _copy2_with_retry(source_path, destination_path, retries=4, delay_seconds=0.35)
            return
        except OSError as exc:
            last_error = exc
            if getattr(exc, "winerror", None) not in (5, 32):
                raise
            time.sleep(delay_seconds * (attempt + 1))
    if last_error is not None:
        raise last_error


def _virustotal_lookup(sha256: str, api_key: str) -> dict[str, Any]:
    api_key = str(api_key or "").strip()
    if not api_key:
        return {"status": "skipped", "message": "VirusTotal API key is not configured."}

    request = urllib.request.Request(
        f"https://www.virustotal.com/api/v3/files/{sha256}",
        headers={"x-apikey": api_key},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8", "ignore"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {"status": "unknown", "message": "VirusTotal does not have a report for this hash yet."}
        return {"status": "error", "message": f"VirusTotal lookup failed with HTTP {error.code}."}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}

    stats = (((payload or {}).get("data") or {}).get("attributes") or {}).get("last_analysis_stats") or {}
    malicious = int(stats.get("malicious") or 0)
    suspicious = int(stats.get("suspicious") or 0)
    harmless = int(stats.get("harmless") or 0)
    if malicious > 0 or suspicious > 0:
        return {
            "status": "flagged",
            "message": f"VirusTotal reported {malicious} malicious and {suspicious} suspicious detections.",
            "stats": stats,
        }
    return {
        "status": "clean",
        "message": f"VirusTotal reported {harmless} harmless detections and no malicious flags.",
        "stats": stats,
    }


def _enum_window_titles() -> list[str]:
    user32 = ctypes.windll.user32
    titles: list[str] = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def callback(hwnd: int, lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value.strip()
        if title:
            titles.append(title)
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return titles


def _find_error_titles(exe_name: str) -> set[str]:
    exe_basename = Path(exe_name).name.lower()
    results = set()
    for title in _enum_window_titles():
        normalized = title.lower()
        if exe_basename in normalized or any(token in normalized for token in ERROR_TITLE_SUFFIXES):
            results.add(title)
    return results


def _launch_and_observe(exe_path: Path) -> dict[str, Any]:
    before_titles = _find_error_titles(exe_path.name)
    try:
        process = subprocess.Popen([str(exe_path)], cwd=str(exe_path.parent))
    except OSError as exc:
        if getattr(exc, "winerror", None) == 740:
            return {
                "success": False,
                "admin_requested": True,
                "message": "Launching this executable requires Windows elevation before Guided Fix can verify the candidate automatically.",
                "window_title": "",
                "pid": None,
                "return_code": None,
            }
        raise
    deadline = time.time() + 8.0
    detected_title = ""

    while time.time() < deadline:
        time.sleep(0.75)
        after_titles = _find_error_titles(exe_path.name)
        new_titles = [title for title in after_titles if title not in before_titles]
        if new_titles:
            detected_title = new_titles[0]
            break
        if process.poll() is not None and process.returncode not in (None, 0):
            break

    if detected_title:
        if process.poll() is None:
            try:
                process.terminate()
            except Exception:
                pass
        return {
            "success": False,
            "admin_requested": False,
            "message": f"The same family of error dialog appeared again: {detected_title}",
            "window_title": detected_title,
            "pid": process.pid,
            "return_code": process.poll(),
        }

    if process.poll() is None:
        return {
            "success": True,
            "admin_requested": False,
            "message": "The executable stayed open without the same error dialog reappearing during the observation window.",
            "window_title": "",
            "pid": process.pid,
            "return_code": None,
        }

    if process.returncode == 0:
        return {
            "success": True,
            "admin_requested": False,
            "message": "The executable exited cleanly without the same error dialog reappearing during the observation window.",
            "window_title": "",
            "pid": process.pid,
            "return_code": process.returncode,
        }

    return {
        "success": False,
        "admin_requested": False,
        "message": f"The executable exited with code {process.returncode} before the observation window completed.",
        "window_title": "",
        "pid": process.pid,
        "return_code": process.returncode,
    }


def _candidate_sort_key(candidate: dict[str, Any]) -> tuple[Any, ...]:
    metadata = candidate.get("metadata", {})
    version = str(metadata.get("file_version") or "").lower()
    numeric_parts = []
    for chunk in re.findall(r"\d+|[a-z]+", version):
        if chunk.isdigit():
            numeric_parts.append((0, int(chunk)))
        else:
            numeric_parts.append((1, chunk))
    source_path = str(candidate.get("source_path", "")).lower()
    source_size = int(candidate.get("source_size", 0) or 0)
    return (
        0 if metadata.get("export_match") else 1,
        0 if metadata.get("preferred_export_match") else 1,
        0 if "mss32 (2)" in source_path else 1,
        source_size if source_size > 0 else 10**9,
        numeric_parts,
        source_path,
    )


def inspect_local_dll_candidates(
    *,
    exe_path: str,
    issue_text: str = "",
    issue_explanation: str = "",
    dll_name: str = "",
    candidate_paths: list[str] | None = None,
) -> dict[str, Any]:
    exe_file = Path(str(exe_path or "")).expanduser()
    if not exe_file.exists():
        raise FileNotFoundError("The target executable path does not exist.")

    clues = _parse_issue_clues(issue_text, issue_explanation, dll_name)
    resolved_dll_name = clues["dll_name"]
    expected_export = clues["expected_export"]
    preferred_export = clues.get("preferred_export", "")
    if not resolved_dll_name:
        raise RuntimeError("The analyzer could not determine which DLL should be tested for this issue yet.")

    sources = _discover_candidate_sources(resolved_dll_name, candidate_paths)
    if not sources:
        raise FileNotFoundError(f"No local candidate archives were found for {resolved_dll_name}.")

    inspection_root = AUTOMATION_ROOT / "inspect"
    inspection_root.mkdir(parents=True, exist_ok=True)
    workspace = _workspace_dir(inspection_root, _safe_stem(exe_file))

    candidates: list[dict[str, Any]] = []
    for index, source_path in enumerate(sources, start=1):
        candidate_dir = workspace / f"{index:02d}-{_safe_stem(source_path)}"
        candidate_dir.mkdir(parents=True, exist_ok=True)
        try:
            extracted_path = _extract_candidate(source_path, resolved_dll_name, candidate_dir)
            metadata = _inspect_dll(extracted_path, expected_export, preferred_export)
            candidates.append(
                {
                    "source_path": str(source_path),
                    "candidate_path": str(extracted_path),
                    "sha256": _sha256(extracted_path),
                    "source_size": source_path.stat().st_size if source_path.exists() else 0,
                    "metadata": metadata,
                }
            )
        except Exception as exc:
            candidates.append(
                {
                    "source_path": str(source_path),
                    "candidate_path": "",
                    "sha256": "",
                    "source_size": source_path.stat().st_size if source_path.exists() else 0,
                    "metadata": {
                        "file_version": "",
                        "product_version": "",
                        "description": "",
                        "company": "",
                        "export_count": 0,
                        "export_match": False,
                        "preferred_export_match": False,
                        "exports_preview": [],
                    },
                    "error": str(exc),
                }
            )

    ordered_candidates, plan = _plan_candidate_attempt_order(
        candidates=candidates,
        dll_name=resolved_dll_name,
        exe_path=str(exe_file),
        issue_text=issue_text,
        issue_explanation=issue_explanation,
    )

    return {
        "dll_name": resolved_dll_name,
        "expected_export": expected_export,
        "preferred_export": preferred_export,
        "exe_path": str(exe_file),
        "attempt_strategy": plan.get("strategy", []),
        "llm_versions": plan.get("llm_versions", []),
        "candidates": ordered_candidates,
    }


def run_local_dll_repair(
    *,
    exe_path: str,
    issue_text: str = "",
    issue_explanation: str = "",
    dll_name: str = "",
    candidate_paths: list[str] | None = None,
    max_attempts: int | None = None,
) -> dict[str, Any]:
    policy = load_download_policy()
    attempt_limit = max(1, min(5, int(max_attempts or policy.get("max_version_attempts", 5) or 5)))
    inspection = inspect_local_dll_candidates(
        exe_path=exe_path,
        issue_text=issue_text,
        issue_explanation=issue_explanation,
        dll_name=dll_name,
        candidate_paths=candidate_paths,
    )

    exe_file = Path(inspection["exe_path"])
    dll_name = inspection["dll_name"]
    target_dll_path = exe_file.parent / dll_name
    run_root = AUTOMATION_ROOT / "runs"
    run_root.mkdir(parents=True, exist_ok=True)
    workspace = _workspace_dir(run_root, _safe_stem(exe_file))
    backup_dir = workspace / "backup"
    backup_dir.mkdir(parents=True, exist_ok=True)

    preflight_cleanup = _stop_processes_for_executable(exe_file)
    original_backup = ""
    if target_dll_path.exists():
        original_backup_path = backup_dir / target_dll_path.name
        _copy_for_guided_fix(
            target_dll_path,
            original_backup_path,
            operation="Original DLL backup",
            cleanup_result=preflight_cleanup,
        )
        original_backup = str(original_backup_path)

    attempts: list[dict[str, Any]] = []
    success = False
    successful_path = ""
    manual_verification_pending = False

    for candidate in inspection["candidates"][:attempt_limit]:
        if candidate.get("error"):
            attempts.append(
                {
                    **candidate,
                    "status": "skipped",
                    "message": str(candidate["error"]),
                    "defender_scan": {"status": "skipped", "message": "Candidate extraction failed before scanning."},
                    "virustotal": {"status": "skipped", "message": "Candidate extraction failed before lookup."},
                    "launch": {"success": False, "message": "Launch skipped."},
                }
            )
            continue

        candidate_path = Path(candidate["candidate_path"])
        defender_result = _defender_scan(candidate_path) if policy.get("scan_with_defender", True) else {
            "status": "skipped",
            "message": "Windows Defender scanning is disabled in download automation settings.",
        }
        virustotal_result = _virustotal_lookup(candidate["sha256"], policy.get("virustotal_api_key", "")) if policy.get("check_virustotal") else {
            "status": "skipped",
            "message": "VirusTotal hash lookup is disabled in download automation settings.",
        }

        process_cleanup = _stop_processes_for_executable(exe_file)
        deployment_path = workspace / f"deployed-{_safe_stem(Path(candidate['source_path']))}" / dll_name
        deployment_path.parent.mkdir(parents=True, exist_ok=True)
        existing_target_hash = ""
        if target_dll_path.exists() and str(candidate.get("sha256") or "").strip():
            try:
                if _wait_for_file_access(target_dll_path, write=False, timeout_seconds=6.0, poll_seconds=0.5):
                    existing_target_hash = _sha256(target_dll_path)
            except Exception:
                existing_target_hash = ""

        deployment_status = "copied"
        deployment_note = ""
        if existing_target_hash and existing_target_hash == str(candidate.get("sha256") or "").strip():
            deployment_status = "already_present"
            deployment_note = "Matching DLL candidate was already present beside the EXE, so Guided Fix skipped the file swap."
        else:
            _copy_for_guided_fix(
                candidate_path,
                deployment_path,
                operation="Candidate staging copy",
                cleanup_result=process_cleanup,
            )
            _copy_for_guided_fix(
                candidate_path,
                target_dll_path,
                operation="Target DLL deployment",
                cleanup_result=process_cleanup,
                exclusive_target=True,
            )

        launch_result = _launch_and_observe(exe_file)
        attempt_status = "failed"
        if launch_result.get("admin_requested"):
            attempt_status = "admin_requested"
            manual_verification_pending = True
            successful_path = str(target_dll_path)
        elif launch_result["success"]:
            attempt_status = "success"
            success = True
            successful_path = str(target_dll_path)

        attempts.append(
            {
                **candidate,
                "status": attempt_status,
                "message": (
                    f"{deployment_note} {launch_result['message']}".strip()
                    if deployment_note
                    else launch_result["message"]
                ),
                "defender_scan": defender_result,
                "virustotal": virustotal_result,
                "process_cleanup": process_cleanup,
                "deployment_status": deployment_status,
                "launch": launch_result,
                "deployed_path": str(target_dll_path),
            }
        )

        if success or manual_verification_pending:
            break

    restored_original = False
    if not success and not manual_verification_pending and original_backup:
        restore_cleanup = _stop_processes_for_executable(exe_file)
        _copy_for_guided_fix(
            Path(original_backup),
            target_dll_path,
            operation="Original DLL restore",
            cleanup_result=restore_cleanup,
            exclusive_target=True,
        )
        restored_original = True

    return {
        "dll_name": dll_name,
        "expected_export": inspection["expected_export"],
        "preferred_export": inspection.get("preferred_export", ""),
        "exe_path": str(exe_file),
        "attempt_strategy": inspection.get("attempt_strategy", []),
        "llm_versions": inspection.get("llm_versions", []),
        "success": success,
        "manual_verification_pending": manual_verification_pending,
        "restored_original": restored_original,
        "successful_path": successful_path,
        "backup_path": original_backup,
        "preflight_process_cleanup": preflight_cleanup,
        "attempt_limit": attempt_limit,
        "attempts": attempts,
        "policy": {
            "allow_remote_downloads": policy.get("allow_remote_downloads", False),
            "trusted_domains": policy.get("trusted_domains", []),
            "max_version_attempts": policy.get("max_version_attempts", 5),
            "scan_with_defender": policy.get("scan_with_defender", True),
            "check_virustotal": policy.get("check_virustotal", False),
            "virustotal_configured": bool(policy.get("virustotal_api_key")),
        },
    }


def run_remote_dll_repair(
    *,
    exe_path: str,
    issue_text: str = "",
    issue_explanation: str = "",
    dll_name: str = "",
    source_urls: list[str] | None = None,
    max_attempts: int | None = None,
) -> dict[str, Any]:
    policy = load_download_policy()
    if not policy.get("allow_remote_downloads", False):
        raise PermissionError("Remote guided downloads are disabled in settings.")

    attempt_limit = max(1, min(5, int(max_attempts or policy.get("max_version_attempts", 5) or 5)))
    clues = _parse_issue_clues(issue_text, issue_explanation, dll_name)
    resolved_dll_name = clues["dll_name"]
    if not resolved_dll_name:
        raise RuntimeError("The analyzer could not determine which DLL should be downloaded for this issue yet.")

    normalized_sources = _dedupe_text_items([
        str(item or "").strip()
        for item in (source_urls or [])
        if str(item or "").strip()
    ])
    normalized_sources = _expand_remote_sources(normalized_sources, resolved_dll_name)
    if not normalized_sources:
        raise FileNotFoundError("No remote source URLs were provided for remote DLL repair.")

    allowed_sources = []
    blocked_sources = []
    for source_url in normalized_sources:
        host = urlparse(source_url).hostname or ""
        if trusted_domain_allowed(host):
            allowed_sources.append(source_url)
        else:
            blocked_sources.append({
                "url": source_url,
                "host": _normalize_domain(host),
                "message": "This source is not trusted yet in download automation settings.",
            })

    if not allowed_sources:
        raise PermissionError("None of the provided remote sources are trusted in download automation settings.")

    remote_root = AUTOMATION_ROOT / "remote"
    remote_root.mkdir(parents=True, exist_ok=True)
    workspace = _workspace_dir(remote_root, _safe_stem(Path(exe_path)))
    downloaded_paths: list[str] = []
    download_records: list[dict[str, Any]] = []
    browser_sessions: list[dict[str, Any]] = []
    discovered_remote_candidates: list[dict[str, Any]] = []
    discovery_limit = max(12, attempt_limit * 3)

    for source_url in allowed_sources:
        discovery = _discover_downloadable_urls(source_url, resolved_dll_name, workspace, max_links=discovery_limit)
        browser_sessions.extend(discovery.get("steps", []))
        for candidate in discovery.get("downloads", []):
            discovered_remote_candidates.append({
                **candidate,
                "source_url": source_url,
                "source_path": candidate.get("download_url", ""),
            })

    ordered_remote_candidates, remote_plan = _plan_candidate_attempt_order(
        candidates=discovered_remote_candidates,
        dll_name=resolved_dll_name,
        exe_path=exe_path,
        issue_text=issue_text,
        issue_explanation=issue_explanation,
    )

    for candidate in ordered_remote_candidates[:attempt_limit]:
        try:
            downloaded = _download_candidate_file(
                candidate["download_url"],
                workspace / "downloads",
                candidate.get("source_page", candidate.get("source_url", "")),
            )
            downloaded_paths.append(downloaded["path"])
            download_records.append({
                "source_url": candidate.get("source_url", ""),
                "download_url": candidate["download_url"],
                "via": candidate.get("via", "direct"),
                "version": candidate.get("version", ""),
                **downloaded,
            })
        except Exception as exc:
            download_records.append({
                "source_url": candidate.get("source_url", ""),
                "download_url": candidate["download_url"],
                "via": candidate.get("via", "direct"),
                "version": candidate.get("version", ""),
                "error": str(exc),
            })

    if not downloaded_paths:
        return {
            "dll_name": resolved_dll_name,
            "expected_export": clues["expected_export"],
            "exe_path": str(Path(exe_path).expanduser()),
            "success": False,
            "attempt_limit": attempt_limit,
            "attempt_strategy": remote_plan.get("strategy", []),
            "llm_versions": remote_plan.get("llm_versions", []),
            "downloads": download_records,
            "browser_sessions": browser_sessions,
            "blocked_sources": blocked_sources,
            "policy": {
                "allow_remote_downloads": policy.get("allow_remote_downloads", False),
                "trusted_domains": policy.get("trusted_domains", []),
            },
            "message": "No downloadable candidates were retrieved from the selected trusted sources.",
        }

    download_hash_lookup: dict[str, str] = {}
    for original_path in downloaded_paths:
        try:
            download_hash_lookup[original_path] = _sha256(Path(original_path))
        except Exception:
            continue

    dedupe_result = _dedupe_matching_downloads(
        dll_name=resolved_dll_name,
        extra_dirs=[workspace / "downloads"],
    )
    canonical_lookup = {
        _sha256(Path(path)): path
        for path in dedupe_result.get("kept_paths", [])
        if Path(path).exists()
    }
    canonical_downloaded_paths: list[str] = []
    seen_paths: set[str] = set()
    for original_path in downloaded_paths:
        original_hash = download_hash_lookup.get(original_path, "")
        canonical_path = canonical_lookup.get(original_hash, original_path) if original_hash else original_path
        normalized = str(Path(canonical_path).resolve()).lower()
        if normalized in seen_paths:
            continue
        seen_paths.add(normalized)
        canonical_downloaded_paths.append(canonical_path)
    downloaded_paths = canonical_downloaded_paths

    local_result = run_local_dll_repair(
        exe_path=exe_path,
        issue_text=issue_text,
        issue_explanation=issue_explanation,
        dll_name=resolved_dll_name,
        candidate_paths=downloaded_paths,
        max_attempts=attempt_limit,
    )

    download_lookup = {str(Path(record["path"]).resolve()).lower(): record for record in download_records if record.get("path")}
    decorated_attempts = []
    for attempt in local_result.get("attempts", []):
        source_path = str(attempt.get("source_path") or "")
        remote_record = download_lookup.get(str(Path(source_path).resolve()).lower())
        decorated_attempt = dict(attempt)
        if remote_record:
            decorated_attempt["remote_source_url"] = remote_record.get("source_url", "")
            decorated_attempt["remote_download_url"] = remote_record.get("download_url", "")
            decorated_attempt["download_via"] = remote_record.get("via", "")
        decorated_attempts.append(decorated_attempt)

    return {
        **local_result,
        "attempt_strategy": remote_plan.get("strategy", []) or local_result.get("attempt_strategy", []),
        "llm_versions": remote_plan.get("llm_versions", []) or local_result.get("llm_versions", []),
        "attempts": decorated_attempts,
        "downloads": download_records,
        "duplicates_removed": dedupe_result.get("removed_paths", []),
        "browser_sessions": browser_sessions,
        "blocked_sources": blocked_sources,
        "message": (
            "Trusted remote sources were browsed, downloadable candidates were retrieved, and Guided Fix tested them beside the target EXE."
        ),
    }


def run_instant_dll_autofix(
    *,
    exe_path: str,
    issue_text: str = "",
    issue_explanation: str = "",
    dll_name: str = "",
    source_urls: list[str] | None = None,
    max_attempts: int | None = None,
) -> dict[str, Any]:
    policy = load_download_policy()
    attempt_limit = max(1, min(5, int(max_attempts or policy.get("max_version_attempts", 5) or 5)))
    clues = _parse_issue_clues(issue_text, issue_explanation, dll_name)
    resolved_dll_name = clues["dll_name"]
    if not resolved_dll_name:
        raise RuntimeError("The analyzer could not determine which DLL should be tested for this issue yet.")

    normalized_sources = _dedupe_text_items([
        str(item or "").strip()
        for item in (source_urls or [])
        if str(item or "").strip()
    ])
    if not normalized_sources:
        normalized_sources = [
            f"https://www.dll-files.com/{resolved_dll_name.lower()}.html",
            f"https://www.dll-files.com/search/?q={quote(resolved_dll_name.lower())}",
        ]
    normalized_sources = _expand_remote_sources(normalized_sources, resolved_dll_name)

    trusted_sources = []
    blocked_sources = []
    for source_url in normalized_sources:
        host = urlparse(source_url).hostname or ""
        if trusted_domain_allowed(host):
            trusted_sources.append(source_url)
        else:
            blocked_sources.append({
                "url": source_url,
                "host": _normalize_domain(host),
                "message": "This source is not trusted yet in download automation settings.",
            })

    browser_result: dict[str, Any] | None = None
    browser_error = ""
    browser_source_url = ""
    downloaded_paths: list[str] = []
    duplicates_removed: list[str] = []
    browser_download_records: list[dict[str, Any]] = []

    if policy.get("allow_remote_downloads", False) and trusted_sources:
        browser_source_url = _best_source_url(trusted_sources, resolved_dll_name)
        try:
            browser_result = open_remote_download_browser(
                source_url=browser_source_url,
                issue_text=issue_text,
                issue_explanation=issue_explanation,
                dll_name=resolved_dll_name,
            )
            browser_result["source_url"] = browser_source_url
            downloaded_path = str(browser_result.get("downloaded_path") or "").strip()
            if downloaded_path:
                downloaded_paths.append(downloaded_path)
                browser_download_records.append({
                    "source_url": browser_source_url,
                    "download_url": browser_result.get("download_url", ""),
                    "final_url": browser_result.get("download_url", ""),
                    "version": browser_result.get("selected_version", ""),
                    "path": downloaded_path,
                    "via": "selenium-visible",
                })
            duplicates_removed.extend([str(path) for path in (browser_result.get("duplicates_removed") or []) if str(path).strip()])
        except Exception as exc:
            browser_error = str(exc)

    candidate_paths: list[str] = []
    seen_candidate_paths: set[str] = set()
    for path_value in downloaded_paths:
        try:
            normalized_path = str(Path(path_value).resolve()).lower()
        except Exception:
            normalized_path = str(path_value).lower()
        if normalized_path in seen_candidate_paths:
            continue
        seen_candidate_paths.add(normalized_path)
        candidate_paths.append(path_value)

    for candidate in _discover_candidate_sources(resolved_dll_name):
        try:
            normalized_path = str(candidate.resolve()).lower()
        except Exception:
            normalized_path = str(candidate).lower()
        if normalized_path in seen_candidate_paths:
            continue
        seen_candidate_paths.add(normalized_path)
        candidate_paths.append(str(candidate))

    if candidate_paths:
        local_result = run_local_dll_repair(
            exe_path=exe_path,
            issue_text=issue_text,
            issue_explanation=issue_explanation,
            dll_name=resolved_dll_name,
            candidate_paths=candidate_paths,
            max_attempts=attempt_limit,
        )
        download_lookup = {
            str(Path(record["path"]).resolve()).lower(): record
            for record in browser_download_records
            if record.get("path")
        }
        decorated_attempts = []
        for attempt in local_result.get("attempts", []):
            source_path = str(attempt.get("source_path") or "")
            decorated_attempt = dict(attempt)
            try:
                remote_record = download_lookup.get(str(Path(source_path).resolve()).lower())
            except Exception:
                remote_record = None
            if remote_record:
                decorated_attempt["remote_source_url"] = remote_record.get("source_url", "")
                decorated_attempt["remote_download_url"] = remote_record.get("download_url", "")
                decorated_attempt["download_via"] = remote_record.get("via", "")
            decorated_attempts.append(decorated_attempt)

        message_parts: list[str] = []
        if browser_result and browser_result.get("downloaded_path"):
            message_parts.append(
                "Ctrl+U triggered the visible browser download, then Guided Fix placed the best DLL candidate beside the EXE and tested it automatically."
            )
        elif browser_error:
            message_parts.append(
                "The visible browser step could not finish cleanly, so Guided Fix continued with locally available DLL candidates."
            )
        else:
            message_parts.append(
                "Guided Fix skipped the browser step and tested locally available DLL candidates automatically."
            )

        if local_result.get("manual_verification_pending"):
            message_parts.append(
                "Windows elevation is still required before the app can confirm the launch automatically."
            )
        elif not local_result.get("success"):
            message_parts.append(
                "No tested candidate cleared the issue within the current attempt limit."
            )

        return {
            **local_result,
            "attempts": decorated_attempts,
            "downloads": browser_download_records,
            "duplicates_removed": _dedupe_text_items(duplicates_removed),
            "blocked_sources": blocked_sources,
            "browser_result": browser_result,
            "browser_error": browser_error,
            "selected_source_url": browser_source_url,
            "message": " ".join(message_parts).strip(),
        }

    if policy.get("allow_remote_downloads", False) and trusted_sources:
        remote_result = run_remote_dll_repair(
            exe_path=exe_path,
            issue_text=issue_text,
            issue_explanation=issue_explanation,
            dll_name=resolved_dll_name,
            source_urls=trusted_sources,
            max_attempts=attempt_limit,
        )
        extra_downloads = list(remote_result.get("downloads") or [])
        if browser_download_records:
            extra_downloads = [*browser_download_records, *extra_downloads]
        extra_duplicates = _dedupe_text_items([
            *duplicates_removed,
            *(remote_result.get("duplicates_removed") or []),
        ])
        return {
            **remote_result,
            "downloads": extra_downloads,
            "duplicates_removed": extra_duplicates,
            "blocked_sources": blocked_sources or remote_result.get("blocked_sources", []),
            "browser_result": browser_result,
            "browser_error": browser_error,
            "selected_source_url": browser_source_url,
            "message": (
                "Ctrl+U started the full automatic DLL repair flow. "
                + str(remote_result.get("message") or "").strip()
            ).strip(),
        }

    if blocked_sources:
        raise PermissionError("No trusted source is available for automatic remote download, and no local DLL candidates were found.")

    raise FileNotFoundError(f"No local or remote DLL candidates were available for {resolved_dll_name}.")
