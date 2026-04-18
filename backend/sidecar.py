from __future__ import annotations

import os
import sys
from pathlib import Path

import uvicorn


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    if str(base_dir) not in sys.path:
        sys.path.insert(0, str(base_dir))

    os.chdir(base_dir)
    import main as app_main

    port = int(os.getenv("CTRL_YOU_BACKEND_PORT", "8000"))
    uvicorn.run(app_main.app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
