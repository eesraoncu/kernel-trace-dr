"""Command line entry point.

    python -m capture status
    python -m capture priority_inversion_bug                 # Bug Zoo binary, uploaded from bug_zoo/build
    python -m capture my_app --binary ./my_app --mode duration --seconds 2 -- --my-arg 1
"""

from __future__ import annotations

import argparse
import json
import sys

from .target import CaptureError, QnxTarget, capture_trace


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m capture", description="Capture a QNX kernel trace.")
    ap.add_argument("program", help="program to run on the target, or 'status'")
    ap.add_argument("args", nargs="*", help="program arguments (after --)")
    ap.add_argument("--binary", help="local binary to upload (default: bug_zoo/build/x86_64/<program>)")
    ap.add_argument("--mode", choices=["self", "duration"], default="self",
                    help="self: program starts/stops tracing itself (Bug Zoo); duration: trace N seconds")
    ap.add_argument("--seconds", type=float, default=1.0, help="trace length in duration mode")
    ap.add_argument("--out-dir", default=None, help="where to put the .kev (default: traces/)")
    ap.add_argument("--name", help="file name without extension")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    target = QnxTarget()
    try:
        if args.program == "status":
            result = target.status()
        else:
            kwargs = {"out_dir": args.out_dir} if args.out_dir else {}
            result = capture_trace(args.program, args=args.args, mode=args.mode, seconds=args.seconds,
                                   binary=args.binary, name=args.name, target=target, **kwargs)
    except CaptureError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json or args.program == "status":
        print(json.dumps(result, indent=2))
    else:
        print(f"trace: {result['kev']} ({result['size_bytes']} bytes)")
        print(f"text : {result['txt'] or '(traceprinter not on PATH; source qnxsdp-env.sh)'}")
        print(f"cmd  : {result['tracelogger']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
