from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
BACKEND_DIR = ROOT / "backend"
BACKEND_DIST_DIR = ROOT / "backend-dist"
PYI_WORK_DIR = ROOT / ".pyinstaller-work"
PYI_SPEC_DIR = ROOT / ".pyinstaller-spec"
RELEASE_DIR = ROOT / "src-tauri" / "target" / "release"
SIDECAR_NAME = "ctrl-you-backend"


def run(command: list[str], cwd: Path) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def stop_running_release_processes() -> None:
    if os.name != "nt":
        return

    for image_name in ("CTRL+YOU.exe", "ctrl-you-backend.exe"):
        subprocess.run(
            ["taskkill", "/F", "/IM", image_name],
            cwd=ROOT,
            check=False,
            capture_output=True,
        )


def build_frontend() -> None:
    npm_command = "npm.cmd" if os.name == "nt" else "npm"
    run([npm_command, "run", "build"], FRONTEND_DIR)


def build_backend_sidecar() -> None:
    if BACKEND_DIST_DIR.exists():
        shutil.rmtree(BACKEND_DIST_DIR)
    BACKEND_DIST_DIR.mkdir(parents=True, exist_ok=True)
    PYI_WORK_DIR.mkdir(parents=True, exist_ok=True)
    PYI_SPEC_DIR.mkdir(parents=True, exist_ok=True)

    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        SIDECAR_NAME,
        "--distpath",
        str(BACKEND_DIST_DIR),
        "--workpath",
        str(PYI_WORK_DIR),
        "--specpath",
        str(PYI_SPEC_DIR),
        "--paths",
        str(BACKEND_DIR),
        "--collect-submodules",
        "google.genai",
        "--collect-submodules",
        "openai",
        "--collect-submodules",
        "pycaw",
        "--hidden-import",
        "comtypes",
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        str(BACKEND_DIR / "sidecar.py"),
    ]
    run(command, ROOT)

    sidecar_exe = BACKEND_DIST_DIR / f"{SIDECAR_NAME}.exe"
    RELEASE_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(sidecar_exe, RELEASE_DIR / sidecar_exe.name)


def main() -> None:
    stop_running_release_processes()
    build_frontend()
    build_backend_sidecar()


if __name__ == "__main__":
    main()
