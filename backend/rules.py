from __future__ import annotations

import re
from urllib.parse import quote
from typing import Any

from fastapi import HTTPException

from issue_profiles import detect_issue_signature, get_issue_profile


DLL_NAME_PATTERN = re.compile(r"\b([A-Za-z0-9][A-Za-z0-9._-]{1,95}\.dll)\b", re.IGNORECASE)

VC_REDIST_PREFIXES = (
    "vcruntime",
    "msvcp",
    "msvcr",
    "vccorlib",
    "concrt",
    "atl",
    "mfc",
    "mfcm",
)
DIRECTX_PREFIXES = (
    "d3dx",
    "d3dcompiler",
    "d3dcsx",
    "xinput",
    "xaudio",
    "x3daudio",
    "xact",
)
WINDOWS_API_PREFIXES = ("api-ms-win-", "ext-ms-win-")
INTEL_DRIVER_HINTS = ("intel", "intel graphics", "intel arc", "intel uhd", "intel hd graphics", "chipset")
NVIDIA_DRIVER_HINTS = ("nvidia", "geforce", "rtx", "gtx", "quadro", "studio driver")
AMD_DRIVER_HINTS = ("amd", "radeon", "adrenalin", "ryzen chipset", "firepro")
MISSING_DLL_HINTS = (
    "was not found",
    "is missing",
    "missing from your computer",
    "could not be found",
    "could not be located",
    "can't start because",
    "cannot start because",
    "cannot proceed because",
    "the code execution cannot proceed",
    "0xc000007b",
    "entry point could not be located",
    "bad image",
)
ENTRY_POINT_HINTS = (
    "entry point not found",
    "procedure entry point",
    "entry point could not be located",
    "could not be located in the dynamic link library",
)
MILES_AUDIO_HINTS = (
    "mss32",
    "ail_",
    "ail ",
    "miles sound system",
    "set_stream_volume",
    "stream volume",
)


def _extract_dll_name(error_message: str) -> str:
    match = DLL_NAME_PATTERN.search(error_message or "")
    return match.group(1) if match else ""


def _looks_like_missing_dll(error_message: str, dll_name: str) -> bool:
    if not dll_name:
        return False

    normalized = (error_message or "").strip().lower()
    return any(hint in normalized for hint in MISSING_DLL_HINTS)


def _looks_like_entry_point_failure(error_message: str) -> bool:
    normalized = (error_message or "").strip().lower()
    if not normalized:
        return False
    return any(hint in normalized for hint in ENTRY_POINT_HINTS)


def _dll_files_search_url(dll_name: str) -> str:
    return f"https://www.dll-files.com/search/?q={quote(dll_name)}"


def _dll_files_detail_url(dll_name: str) -> str:
    normalized = quote(str(dll_name or "").strip())
    return f"https://www.dll-files.com/{normalized}.html"


def _resource(label: str, url: str, kind: str) -> dict[str, str]:
    return {"label": label, "url": url, "kind": kind}


def _merge_resources(*resource_groups: list[dict[str, str]]) -> list[dict[str, str]]:
    merged: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for group in resource_groups:
        for resource in group:
            key = (resource.get("label", ""), resource.get("url", ""))
            if key in seen:
                continue
            seen.add(key)
            merged.append(resource)
    return merged


def _vcpp_resources(dll_name: str) -> list[dict[str, str]]:
    return [
        _resource("Microsoft VC++ x64 (latest supported)", "https://aka.ms/vc14/vc_redist.x64.exe", "official"),
        _resource("Microsoft VC++ x86 (latest supported)", "https://aka.ms/vc14/vc_redist.x86.exe", "official"),
        _resource(
            "Microsoft Learn: latest supported VC++ redistributables",
            "https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170",
            "official",
        ),
        _resource(f"DLL-files search for {dll_name}", _dll_files_search_url(dll_name), "manual"),
    ]


def _directx_resources(dll_name: str) -> list[dict[str, str]]:
    return [
        _resource(
            "Microsoft DirectX End-User Runtime Web Installer",
            "https://www.microsoft.com/en-us/download/details.aspx?id=35&lc=1033",
            "official",
        ),
        _resource(
            "Microsoft DirectX End-User Runtimes (June 2010)",
            "https://www.microsoft.com/en-us/download/details.aspx?id=8109",
            "official",
        ),
        _resource(f"DLL-files search for {dll_name}", _dll_files_search_url(dll_name), "manual"),
    ]


def _generic_vendor_resources(dll_name: str) -> list[dict[str, str]]:
    return [
        _resource(f"DLL-files page for {dll_name}", _dll_files_detail_url(dll_name), "manual"),
        _resource(f"DLL-files search for {dll_name}", _dll_files_search_url(dll_name), "manual"),
    ]


def _driver_vendor_resources(error_message: str, signature: str) -> list[dict[str, str]]:
    normalized = (error_message or "").lower()
    if signature != "driver_device" and "driver" not in normalized:
        return []

    resources: list[dict[str, str]] = []

    if any(hint in normalized for hint in INTEL_DRIVER_HINTS):
        resources.extend(
            [
                _resource(
                    "Intel Driver & Support Assistant",
                    "https://www.intel.com/content/www/us/en/support/detect.html",
                    "official",
                ),
                _resource(
                    "Intel Download Center",
                    "https://www.intel.com/content/www/us/en/download-center/home.html",
                    "official",
                ),
            ]
        )

    if any(hint in normalized for hint in NVIDIA_DRIVER_HINTS):
        resources.extend(
            [
                _resource(
                    "NVIDIA Drivers",
                    "https://www.nvidia.com/en-us/drivers/",
                    "official",
                ),
                _resource(
                    "NVIDIA Manual Driver Search",
                    "https://www.nvidia.com/Download/index.aspx",
                    "official",
                ),
            ]
        )

    if any(hint in normalized for hint in AMD_DRIVER_HINTS):
        resources.extend(
            [
                _resource(
                    "AMD Drivers & Support",
                    "https://www.amd.com/en/support",
                    "official",
                ),
                _resource(
                    "AMD Driver Downloads",
                    "https://www.amd.com/en/support/download/drivers.html",
                    "official",
                ),
            ]
        )

    return resources


def _build_game_folder_note(dll_name: str, error_message: str) -> str:
    normalized = (error_message or "").lower()
    if dll_name.lower() == "mss32.dll" or any(term in normalized for term in ("gta", "san andreas", "myriad islands", "gta_sa.exe")):
        return (
            "If this is for GTA San Andreas or a Myriad Islands/modded build, the usual placement is the same folder that contains "
            "gta_sa.exe. Put the DLL beside the game EXE, not in System32, unless the game author explicitly says otherwise."
        )

    return (
        f"If you ever use a manual DLL copy as a last resort, place {dll_name} in the app or game folder that contains the main EXE. "
        "Do not copy random DLLs into C:\\Windows\\System32 or SysWOW64 unless the vendor documentation explicitly tells you to."
    )


def _analyze_entry_point_failure(error_message: str) -> dict[str, Any]:
    normalized = (error_message or "").lower()
    looks_like_miles = any(hint in normalized for hint in MILES_AUDIO_HINTS) or "gta" in normalized or "myriad" in normalized

    resources: list[dict[str, str]] = []
    explanation: str
    causes: list[str]
    fix: str

    if looks_like_miles:
        resources = [
            _resource("DLL-files page for mss32.dll", _dll_files_detail_url("mss32.dll"), "manual"),
            _resource("DLL-files search for mss32.dll", _dll_files_search_url("mss32.dll"), "manual"),
            _resource("Microsoft DirectX End-User Runtime Web Installer", "https://www.microsoft.com/en-us/download/details.aspx?id=35&lc=1033", "official"),
            _resource("Microsoft DirectX End-User Runtimes (June 2010)", "https://www.microsoft.com/en-us/download/details.aspx?id=8109", "official"),
        ]
        explanation = (
            "This looks like the wrong version of mss32.dll or a related Miles Sound System library, not a microphone/privacy problem. "
            "The game found a DLL, but it is not the build that exports the entry point the EXE expects. "
            "Older games and mods often require a specific Miles build, and newer mss32.dll releases are not always interchangeable."
        )
        causes = [
            "The game or mod folder contains the wrong mss32.dll or Miles audio library build",
            "Files from two different game/mod versions were mixed together",
            "A reinstall, archive extract, or antivirus action replaced the original audio DLL with an incompatible copy",
        ]
        fix = (
            "1. Reinstall or re-extract the game or mod from its trusted package so the matching audio DLL is restored.\n"
            "2. Keep the Miles audio DLL next to the game EXE in the game folder; do not move it into System32.\n"
            "3. If one mss32.dll build works and others fail with a new entry-point error, that strongly points to a version mismatch rather than a missing Windows component.\n"
            "4. Older game builds may need an older Miles library, so do not assume the newest mss32.dll is the right one.\n"
            "5. If the issue started after swapping mods or copying DLLs, remove the mismatched files and restore the last known-good game folder.\n"
            "6. If the package is an older game build, install the official Microsoft DirectX runtime below as a prerequisite.\n"
            "7. Use the DLL-files link only as a manual last resort if the trusted package truly does not include the needed file."
        )
    else:
        explanation = (
            "This is an entry-point mismatch. The app found a DLL, but the file is not the version the executable was built against, "
            "so the expected exported function is missing."
        )
        causes = [
            "The application is loading the wrong DLL version from its folder or PATH",
            "A reinstall left a mix of old and new files in the same app directory",
            "A copied 32-bit/64-bit runtime or third-party DLL does not match the program build",
        ]
        fix = (
            "1. Repair or reinstall the affected app from its trusted installer so the matching DLL set is restored.\n"
            "2. Remove manually copied DLLs from the app folder before reinstalling.\n"
            "3. If the app depends on older game runtimes, install the official Microsoft runtime packages the vendor expects.\n"
            "4. Avoid random DLL replacements in Windows system folders."
        )

    return {
        "severity": "warning",
        "language": "Installer",
        "confidence": 94 if looks_like_miles else 91,
        "explanation": explanation,
        "fix": fix,
        "causes": causes,
        "resources": resources,
    }


def _analyze_missing_dll(error_message: str, dll_name: str) -> dict[str, Any]:
    lowered = dll_name.lower()
    resources: list[dict[str, str]]
    causes: list[str]
    explanation: str
    fix: str

    if lowered.startswith(VC_REDIST_PREFIXES):
        resources = _vcpp_resources(dll_name)
        explanation = (
            f"{dll_name} is part of the Microsoft Visual C++ runtime family. The app is usually fine, but the matching VC++ "
            "redistributable is missing, outdated, or mismatched on this Windows install."
        )
        causes = [
            "Microsoft Visual C++ Redistributable is missing or corrupted",
            "The app expects a different x86/x64 runtime than the one currently installed",
            "Windows system files or an older game installer left the runtime in a broken state",
        ]
        fix = (
            f"1. Install or repair the official Microsoft VC++ redistributables from the links below, preferably both x64 and x86.\n"
            f"2. Restart the app or installer after the VC++ repair finishes.\n"
            f"3. If {dll_name} still appears missing, run SFC /scannow and retry.\n"
            f"4. Use the DLL-files link only as a manual last-resort reference, not as the first fix."
        )
    elif lowered.startswith(DIRECTX_PREFIXES):
        resources = _directx_resources(dll_name)
        explanation = (
            f"{dll_name} usually belongs to the legacy DirectX runtime packages used by older games and launchers. "
            "The game is likely missing the extra DirectX components it was built against."
        )
        causes = [
            "Legacy DirectX runtime components were never installed",
            "The game installer skipped its DirectX prerequisite step",
            "A previous mod or cleanup removed the DLL from the game folder",
        ]
        fix = (
            f"1. Install the official Microsoft DirectX End-User Runtime from the links below.\n"
            f"2. Re-open the game or its installer and let it finish any prerequisite setup.\n"
            f"3. If you still need a manual DLL copy, use the app or game folder next to the main EXE rather than System32.\n"
            f"4. Keep the DLL-files search as a last-resort lookup, not the primary repair path."
        )
    elif lowered.startswith(WINDOWS_API_PREFIXES):
        resources = _generic_vendor_resources(dll_name)
        explanation = (
            f"{dll_name} is a Windows API-set DLL reference. Errors like this usually point to damaged Windows components, an unsupported "
            "OS build, or a broken application package rather than a single safe DLL you should download manually."
        )
        causes = [
            "Windows component store is damaged or incomplete",
            "The application targets a newer Windows build than the current system",
            "A broken app package or unofficial DLL replacement changed system files",
        ]
        fix = (
            "1. Repair Windows first with SFC and DISM.\n"
            "2. Install pending Windows updates and then reinstall the affected app.\n"
            "3. Avoid copying API-set DLLs into System32 manually because that often makes the Windows image less stable."
        )
    elif lowered == "mss32.dll":
        resources = _generic_vendor_resources(dll_name)
        explanation = (
            "mss32.dll is commonly shipped with games because it belongs to the Miles Sound System middleware stack. "
            "When it is missing, the game or mod package is usually incomplete, quarantined, or copied into the wrong folder."
        )
        causes = [
            "The game/mod archive was extracted incompletely",
            "Antivirus or cleanup tools removed the DLL from the game folder",
            "The DLL is being placed in the wrong folder instead of beside the game EXE",
        ]
        fix = (
            f"1. Reinstall or re-extract the game/mod from the trusted source first.\n"
            f"2. If you use a manual DLL copy, place {dll_name} in the same folder as the game's main EXE, for example beside gta_sa.exe.\n"
            f"3. Do not copy {dll_name} into System32 by default.\n"
            f"4. Use the DLL-files search only as a manual fallback if the original game package truly does not include it."
        )
    else:
        resources = _generic_vendor_resources(dll_name)
        explanation = (
            f"{dll_name} looks like an application-specific DLL. The safest fix is normally to repair or reinstall the app or game that "
            "owns it, because vendor DLLs often expect to live next to that program's EXE and match that exact build."
        )
        causes = [
            "The application folder is incomplete or corrupted",
            "An antivirus action removed the DLL from the app/game directory",
            "A mod, cracked package, or copied DLL does not match the installed app version",
        ]
        fix = (
            f"1. Repair or reinstall the affected app/game from its trusted installer first.\n"
            f"2. If you choose a manual DLL replacement, keep it in the application folder beside the main EXE.\n"
            f"3. Avoid placing {dll_name} into Windows system folders unless the software vendor explicitly instructs you to."
        )

    placement_note = _build_game_folder_note(dll_name, error_message)
    if placement_note not in fix:
        fix = f"{fix}\n5. {placement_note}"

    return {
        "severity": "warning",
        "language": "Installer",
        "confidence": 93,
        "explanation": explanation,
        "fix": fix,
        "causes": causes,
        "resources": resources,
    }


def analyze_error_text(error_message: str, language_hint: str = "") -> dict[str, Any]:
    if not error_message.strip():
        raise HTTPException(status_code=422, detail="error_message must not be empty")

    signature = detect_issue_signature(error_message)
    dll_name = _extract_dll_name(error_message)
    if _looks_like_missing_dll(error_message, dll_name) or (dll_name and signature == "dll_runtime_missing"):
        analysis = _analyze_missing_dll(error_message, dll_name)
        analysis["language"] = language_hint.strip() or analysis["language"]
        return analysis
    if _looks_like_entry_point_failure(error_message):
        analysis = _analyze_entry_point_failure(error_message)
        analysis["language"] = language_hint.strip() or analysis["language"]
        return analysis

    profile = get_issue_profile(signature)
    language = language_hint.strip() or profile["language"]
    resources = _merge_resources(profile.get("resources", []), _driver_vendor_resources(error_message, signature))
    fix = profile["fix"]
    if resources and signature == "driver_device":
        fix = (
            f"{fix} If Windows Update does not find the right package, use the official vendor download links below for the manual driver page."
        )

    return {
        "severity": profile["severity"],
        "language": language,
        "confidence": profile["confidence"],
        "explanation": profile["explanation"],
        "fix": fix,
        "causes": profile["causes"],
        "resources": resources,
    }
