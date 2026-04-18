from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "CTRL+YOU"
SOURCE_DIR = Path(__file__).resolve().parent


def source_dir() -> Path:
    return SOURCE_DIR


def executable_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return SOURCE_DIR


def user_data_dir() -> Path:
    base = os.getenv("LOCALAPPDATA")
    if base:
        root = Path(base)
    else:
        root = Path.home() / "AppData" / "Local"
    path = root / APP_DIR_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def runtime_data_dir() -> Path:
    if getattr(sys, "frozen", False):
        return user_data_dir()
    return SOURCE_DIR


def config_search_dirs() -> list[Path]:
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.extend([user_data_dir(), executable_dir()])
    candidates.append(SOURCE_DIR)

    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate.resolve()).lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(candidate)
    return unique
