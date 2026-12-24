"""Filesystem locations (source tree, PyInstaller bundle, per-user data dir)."""
import os
import sys
from pathlib import Path


def root_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[2]


def resource(*parts) -> Path:
    return root_dir().joinpath(*parts)


def data_dir() -> Path:
    env = os.environ.get("ABYSS_HOME")
    if env:
        p = Path(env)
    elif os.name == "nt":
        p = Path(os.environ.get("APPDATA", str(Path.home()))) / "Abyss"
    else:
        p = Path.home() / ".abyss"
    p.mkdir(parents=True, exist_ok=True)
    return p
