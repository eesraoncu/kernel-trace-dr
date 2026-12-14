"""Talks to the QNX target over ssh/scp and captures kernel traces with tracelogger.

Configuration (environment variables):
    KTD_SSH_HOST     ssh host or alias of the target       (default: qnx)
    KTD_SSH_CONFIG   ssh config file                      (default: ~/ktd-qemu/ssh_config if it exists)
    KTD_REMOTE_DIR   directory for programs on the target (default: /data/ktd)
    KTD_TRACE_DIR    where captured traces are saved     (default: <repo>/traces)
"""

from __future__ import annotations

import datetime as _dt
import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BUG_ZOO_BUILD = REPO / "bug_zoo" / "build" / "x86_64"
DEFAULT_SSH_CONFIG = Path.home() / "ktd-qemu" / "ssh_config"


class CaptureError(RuntimeError):
    pass


@dataclass
class QnxTarget:
    host: str = field(default_factory=lambda: os.environ.get("KTD_SSH_HOST", "qnx"))
    ssh_config: str | None = field(default_factory=lambda: os.environ.get(
        "KTD_SSH_CONFIG", str(DEFAULT_SSH_CONFIG) if DEFAULT_SSH_CONFIG.exists() else None))
    remote_dir: str = field(default_factory=lambda: os.environ.get("KTD_REMOTE_DIR", "/data/ktd"))
    timeout: float = 120.0

    def _opts(self) -> list[str]:
        opts = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10"]
        if self.ssh_config:
            opts = ["-F", self.ssh_config] + opts
        return opts

    def ssh(self, command: str, timeout: float | None = None, check: bool = True) -> subprocess.CompletedProcess:
        proc = subprocess.run(["ssh", *self._opts(), self.host, command], capture_output=True, text=True,
                              timeout=timeout or self.timeout)
        if check and proc.returncode != 0:
            raise CaptureError(f"ssh {self.host} '{command}' failed ({proc.returncode}): "
                               f"{proc.stderr.strip() or proc.stdout.strip()}")
        return proc

    def put(self, local: str | Path, remote: str) -> None:
        proc = subprocess.run(["scp", "-q", *self._opts(), str(local), f"{self.host}:{remote}"],
                              capture_output=True, text=True, timeout=self.timeout)
        if proc.returncode != 0:
            raise CaptureError(f"scp to target failed: {proc.stderr.strip()}")

    def get(self, remote: str, local: str | Path) -> None:
        proc = subprocess.run(["scp", "-q", *self._opts(), f"{self.host}:{remote}", str(local)],
                              capture_output=True, text=True, timeout=self.timeout)
        if proc.returncode != 0:
            raise CaptureError(f"scp from target failed: {proc.stderr.strip()}")

    def status(self) -> dict:
        try:
            proc = self.ssh("uname -a; ls /proc/boot | grep procnto; which tracelogger", timeout=15, check=False)
        except subprocess.TimeoutExpired:
            return {"reachable": False, "error": "timeout"}
        if proc.returncode not in (0, 1):
            return {"reachable": False, "error": proc.stderr.strip()}
        lines = proc.stdout.strip().splitlines()
        return {
            "reachable": bool(lines),
            "uname": lines[0] if lines else "",
            "kernel": next((l for l in lines if "procnto" in l), ""),
            "tracelogger": next((l for l in lines if l.endswith("tracelogger")), ""),
            "host": self.host,
        }


def _find_local_binary(program: str, binary: str | Path | None) -> Path | None:
    if binary:
        path = Path(binary)
        if not path.is_file():
            raise CaptureError(f"binary not found: {path}")
        return path
    candidate = BUG_ZOO_BUILD / program
    return candidate if candidate.is_file() else None


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    stamp = _dt.datetime.now().strftime("%H%M%S")
    return path.with_name(f"{path.stem}-{stamp}{path.suffix}")


def tracelogger_command(kev: str, mode: str, seconds: float | None) -> str:
    if mode == "self":
        # Bug Zoo programs start/stop tracing themselves (TraceEvent); tracelogger waits.
        return f"tracelogger -d1 -w -n 0 -f {kev}"
    if mode == "duration":
        return f"tracelogger -w -n 0 -s {seconds or 1} -f {kev}"
    raise CaptureError(f"unknown mode {mode!r} (use 'self' or 'duration')")


def capture_trace(program: str, *, out_dir: str | Path | None = None, name: str | None = None,
                  args: list[str] | None = None, mode: str = "self", seconds: float | None = None,
                  binary: str | Path | None = None, target: QnxTarget | None = None,
                  text: bool = True) -> dict:
    """Run `program` on the QNX target under tracelogger and copy the .kev back.

    mode="self": the program starts/stops tracing itself (Bug Zoo), tracelogger runs with -d1.
    mode="duration": trace the whole system for `seconds` while the program runs.
    """
    target = target or QnxTarget()
    args = args or []
    prog_name = Path(program).name
    local_bin = _find_local_binary(prog_name, binary)

    target.ssh(f"mkdir -p {shlex.quote(target.remote_dir)}")
    remote_bin = f"{target.remote_dir}/{prog_name}"
    if local_bin:
        target.put(local_bin, remote_bin)
        target.ssh(f"chmod +x {shlex.quote(remote_bin)}")

    remote_kev = f"/tmp/ktd_{prog_name}.kev"
    tl_cmd = tracelogger_command(remote_kev, mode, seconds)
    run_cmd = " ".join(shlex.quote(p) for p in [remote_bin, *args])
    if mode == "self":
        script = (f"rm -f {remote_kev}; {tl_cmd} & TL=$!; sleep 1; "
                  f"cd {shlex.quote(target.remote_dir)} && {run_cmd}; RC=$?; "
                  f"sleep 1; kill $TL 2>/dev/null; wait $TL 2>/dev/null; ls -l {remote_kev}; exit $RC")
    else:
        script = (f"rm -f {remote_kev}; {tl_cmd} & TL=$!; sleep 0.5; "
                  f"cd {shlex.quote(target.remote_dir)} && ({run_cmd} & echo $! > /tmp/ktd_prog.pid); "
                  f"wait $TL; kill $(cat /tmp/ktd_prog.pid) 2>/dev/null; ls -l {remote_kev}; exit 0")
    started = _dt.datetime.now()
    proc = target.ssh(script, timeout=max(target.timeout, (seconds or 0) + 60), check=False)
    if "ktd_" not in proc.stdout:
        raise CaptureError(f"no trace file was written on the target:\n{proc.stdout}\n{proc.stderr}")

    out_dir = Path(out_dir or os.environ.get("KTD_TRACE_DIR") or REPO / "traces")
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = name or f"{prog_name}_{started.date().isoformat()}"
    kev = _unique(out_dir / f"{stem}.kev")
    target.get(remote_kev, kev)

    result = {
        "kev": str(kev),
        "txt": None,
        "program": prog_name,
        "args": args,
        "mode": mode,
        "tracelogger": tl_cmd,
        "uploaded": str(local_bin) if local_bin else None,
        "program_exit_code": proc.returncode,
        "program_output": proc.stdout.strip().splitlines()[:-1],
        "captured_at": started.isoformat(timespec="seconds"),
        "size_bytes": kev.stat().st_size,
    }
    if text:
        result["txt"] = to_text(kev)
    return result


def to_text(kev: str | Path) -> str | None:
    """traceprinter output next to the .kev (host SDP). None if traceprinter is not on PATH."""
    if not shutil.which("traceprinter"):
        return None
    kev = Path(kev)
    txt = kev.with_suffix(".txt")
    with open(txt, "w", encoding="utf-8") as fh:
        subprocess.run(["traceprinter", "-f", str(kev)], stdout=fh, check=True)
    return str(txt)
