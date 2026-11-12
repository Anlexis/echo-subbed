"""Where the tool keeps its files.

Run from the repository (`uv run echo-subbed`), everything stays in the current
folder, as it always has. Run as Echo-subbed.app, the bundle is read-only, so
settings, the terms list and logs live in the user's Library instead.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP_NAME = "Echo-subbed"


def frozen() -> bool:
    """True inside the packaged .app."""
    return bool(getattr(sys, "frozen", False))


def data_dir() -> Path:
    """Folder for settings.json, glossary.yaml and logs/."""
    override = os.environ.get("ECHO_SUBBED_HOME")
    if override:
        return Path(override).expanduser()
    if frozen():
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path()


def log_file() -> Path:
    """The packaged app has no terminal; what it would print goes here."""
    return Path.home() / "Library" / "Logs" / APP_NAME / "echo-subbed.log"


def bundled(name: str) -> Path:
    """A file shipped inside the .app (PyInstaller unpacks data next to the code)."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2])) / name


def ensure_data_dir() -> Path:
    """Create the data folder and, the first time, a starter terms list."""
    home = data_dir()
    home.mkdir(parents=True, exist_ok=True)
    glossary, starter = home / "glossary.yaml", bundled("glossary.yaml")
    if not glossary.exists() and starter.is_file() and starter.resolve() != glossary.resolve():
        shutil.copyfile(starter, glossary)
    return home


def fetch_command(repo: str) -> list[str]:
    """The command that downloads one model in a separate process.

    From the repository that is the `hf` tool beside Python. The .app has no
    such tool, so it runs itself with --fetch.
    """
    if frozen():
        return [sys.executable, "--fetch", repo]
    return [str(Path(sys.executable).parent / "hf"), "download", repo]
