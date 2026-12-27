"""Local archive location. Never import Python code from the data directory."""
import os
from pathlib import Path


def library_home():
    override = os.environ.get("EDA_PILOT_LIBRARY")
    if override:
        path = Path(override).expanduser()
        if not path.is_absolute():
            raise ValueError("EDA_PILOT_LIBRARY 必须是本地绝对目录")
        return path.resolve()
    for parent in Path(__file__).resolve().parents:
        if parent.name == "EDA-Pilot" and (parent / "AGENTS.md").is_file():
            path = parent.parent / "电路数据库"
            if path.is_dir():
                return path
            break
    return Path.home() / ".eda-pilot" / "library"


def memory_home():
    path = Path(os.environ.get("EDA_PILOT_MEMORY") or Path.home()/".eda-pilot"/"memory").expanduser()
    if not path.is_absolute():
        raise ValueError("EDA_PILOT_MEMORY 必须是本地绝对目录")
    return path.resolve()
