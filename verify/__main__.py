"""Command line entry point.

    python -m verify traces/priority_inversion_bug_2026-12-08.kev traces/priority_inversion_fixed_2026-12-08.kev
"""

from __future__ import annotations

import argparse
import json
import sys

from .compare import compare_traces, significant


def print_report(result: dict) -> None:
    print(f"before: {result['before']['trace_file']} ({result['before']['findings']} finding(s))")
    print(f"after : {result['after']['trace_file']} ({result['after']['findings']} finding(s))")
    for warning in result["warnings"]:
        print(f"warning: {warning}")
    print(f"\nverdict: {result['verdict'].upper()}")
    for line in result["summary"]:
        print(f"  - {line}")
    if result["metrics"]:
        print("\n  {:<16} {:<44} {:>12} {:>12} {:>8}".format("thread", "metric", "before", "after", "change"))
        for row in (r for r in result["metrics"] if significant(r)):
            fmt = (lambda v: "-" if v is None else f"{v / 1e6:.2f} ms") if row["unit"] == "ns" else \
                  (lambda v: "-" if v is None else str(v))
            change = "" if row["change_pct"] is None else f"{row['change_pct']:+.0f}%"
            print("  {:<16} {:<44} {:>12} {:>12} {:>8}".format(
                row["thread"][:16], row["metric"][:44], fmt(row["before"]), fmt(row["after"]), change))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m verify", description="Compare a buggy and a fixed trace.")
    ap.add_argument("before", help="trace before the fix (.kev or traceprinter text)")
    ap.add_argument("after", help="trace after the fix")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", help="write JSON to this file")
    args = ap.parse_args(argv)

    result = compare_traces(args.before, args.after)
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    if args.json:
        print(text)
    else:
        print_report(result)
    return 0 if result["verdict"] in ("fixed", "clean") else 1


if __name__ == "__main__":
    sys.exit(main())
