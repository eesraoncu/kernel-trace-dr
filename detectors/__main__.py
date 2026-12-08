"""Command line entry point.

    python -m detectors traces/priority_inversion_bug.txt
    python -m detectors traces/priority_inversion_bug.kev --out findings.json

A .kev file needs QNX traceprinter on PATH (run qnxsdp-env first).
"""

from __future__ import annotations

import argparse
import json
import sys

from .base import NS_PER_MS
from .runner import analyze_path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m detectors", description=__doc__.splitlines()[0])
    ap.add_argument("trace", help=".kev file or traceprinter text output")
    ap.add_argument("--out", help="write findings JSON to this file")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a summary")
    args = ap.parse_args(argv)

    result = analyze_path(args.trace)
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")

    if args.json:
        print(text)
        return 0

    summary = result["summary"]
    print(f"{result['trace_file']}: {summary['events']} events, {summary['threads']} threads, "
          f"{summary['duration_ns'] / NS_PER_MS:.1f} ms, kernel states: {summary['kernel_thread_states']}")
    if not result["findings"]:
        print("No findings.")
        return 0
    for finding in result["findings"]:
        print(f"\n[{finding['id']}] {finding['severity'].upper()} {finding['type']}")
        print(f"  {finding['title']}")
        for line in finding["evidence"]:
            print(f"  - {line}")
        print(f"  fix: {finding['suggested_fix']}")
    if args.out:
        print(f"\nJSON written to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
