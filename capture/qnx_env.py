"""Sets up the QNX SDP environment (like qnxsdp-env.sh) when it was not sourced.

traceprinter needs QNX_HOST and the license configuration in ~/.qnx. Tools started by
other programs (an MCP client, a desktop launcher) do not inherit a sourced shell, so the
SDP is looked up in $KTD_QNX_SDP, $QNX_BASE, then ~/qnx800.
"""

from __future__ import annotations

import os
import platform
import shutil
from pathlib import Path


def ensure_qnx_env() -> str | None:
    """Return the SDP folder used, or None if traceprinter is already usable / no SDP found."""
    if os.environ.get("QNX_HOST") and shutil.which("traceprinter"):
        return None
    for cand in (os.environ.get("KTD_QNX_SDP"), os.environ.get("QNX_BASE"), str(Path.home() / "qnx800")):
        if not cand:
            continue
        base = Path(cand).expanduser()
        machine = "x86_64" if platform.machine() in ("x86_64", "AMD64") else platform.machine()
        host = base / "host" / "linux" / machine
        if not (host / "usr" / "bin" / "traceprinter").exists():
            continue
        os.environ.setdefault("QNX_HOST", str(host))
        os.environ.setdefault("QNX_TARGET", str(base / "target" / "qnx"))
        os.environ.setdefault("QNX_CONFIGURATION_EXCLUSIVE", str(Path.home() / ".qnx"))
        os.environ.setdefault("QNX_CONFIGURATION", os.environ["QNX_CONFIGURATION_EXCLUSIVE"])
        os.environ["PATH"] = os.pathsep.join([str(host / "usr" / "bin"), str(base / "host" / "common" / "bin"),
                                              os.environ.get("PATH", "")])
        return str(base)
    return None
