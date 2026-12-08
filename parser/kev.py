"""Loads a trace from either a binary .kev file or traceprinter text."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .traceprinter import TraceData, parse_file, parse_text


class TraceprinterNotFound(RuntimeError):
    pass


def kev_to_text(path: Path) -> str:
    """Runs QNX traceprinter (host build, on PATH after qnxsdp-env)."""
    exe = shutil.which("traceprinter")
    if exe is None:
        raise TraceprinterNotFound(
            "traceprinter not found. Run qnxsdp-env.bat (Windows) or "
            "source qnxsdp-env.sh (Linux) first, or pass the .txt output instead."
        )
    result = subprocess.run(
        [exe, "-f", str(path)], capture_output=True, text=True, errors="replace", check=True
    )
    return result.stdout


def load_trace(path: str | Path) -> TraceData:
    path = Path(path)
    if path.suffix.lower() == ".kev":
        return parse_text(kev_to_text(path), source=path.name)
    return parse_file(path)
