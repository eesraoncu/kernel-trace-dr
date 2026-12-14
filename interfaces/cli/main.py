"""ktd: Kernel Trace Doctor command line.

    ktd status                                  is the QNX target reachable?
    ktd capture priority_inversion_bug          run a program on the target under tracelogger
    ktd analyze traces/x.kev                    find real-time bugs
    ktd explain traces/x.kev [--ask "..."]      plain-language explanation (local LLM)
    ktd compare before.kev after.kev            before/after the fix
    ktd doctor priority_inversion_bug           capture + analyze + explain in one go
    ktd traces                                  list traces in traces/
"""

from __future__ import annotations

import argparse
import sys

from capture import CaptureError
from explainer.__main__ import _print_explanation
from verify.__main__ import print_report

from .. import service

NS_PER_MS = 1e6


def _print_analysis(doc: dict) -> None:
    s = doc["summary"]
    print(f"{doc['trace_file']}: {s['events']} events, {s['threads']} threads, "
          f"{s['duration_ns'] / NS_PER_MS:.1f} ms")
    if not doc["findings"]:
        print("No findings.")
        return
    for f in doc["findings"]:
        print(f"\n[{f['id']}] {f['severity'].upper()} {f['type']}")
        print(f"  {f['title']}")
        for line in f["evidence"]:
            print(f"  - {line}")
        print(f"  events: {', '.join('#' + str(r) for r in f['event_refs'][:12])}")
        print(f"  fix: {f['suggested_fix']}")


def _print_answer(result: dict) -> None:
    print(f"\nQ: {result['question']}")
    print(f"A: {result['answer']}")
    for claim in result["claims"]:
        print(f"  - {claim['text']}  [{', '.join('#' + str(r) for r in claim['event_refs'])}]")
    if result.get("rejected_claims"):
        print(f"  ({len(result['rejected_claims'])} uncited claim(s) rejected)")


def _print_explain(result: dict) -> None:
    print(f"{result['trace_file']}  (model: {result['llm'] or 'none, template'})")
    if not result["explanations"]:
        print("No findings to explain.")
    for exp in result["explanations"]:
        _print_explanation(exp)


def _capture(args, program: str, name: str | None = None) -> dict:
    res = service.capture(program, args=getattr(args, "args", None), mode=args.mode,
                          seconds=args.seconds, binary=getattr(args, "binary", None), name=name)
    print(f"captured {res['kev']} ({res['size_bytes'] // 1024} KiB) with: {res['tracelogger']}")
    return res


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ktd", description="Kernel Trace Doctor: find and explain "
                                 "real-time bugs in QNX kernel traces.")
    ap.add_argument("--json", action="store_true", help="print JSON")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="check the QNX target")
    sub.add_parser("traces", help="list traces in traces/")

    def capture_opts(p):
        p.add_argument("--mode", choices=["self", "duration"], default="self")
        p.add_argument("--seconds", type=float, default=1.0)

    p = sub.add_parser("capture", help="capture a trace on the QNX target")
    p.add_argument("program")
    p.add_argument("args", nargs="*")
    p.add_argument("--binary")
    p.add_argument("--name")
    capture_opts(p)

    p = sub.add_parser("analyze", help="find real-time bugs in a trace")
    p.add_argument("trace")

    for name, help_ in (("explain", "explain the findings in plain language"),
                        ("doctor", "capture a program, analyze and explain")):
        p = sub.add_parser(name, help=help_)
        p.add_argument("trace" if name == "explain" else "program")
        p.add_argument("--ask", help="free question, e.g. 'Why does my control loop jitter?'")
        p.add_argument("--finding", help="only this finding id")
        p.add_argument("--lang", choices=["en", "tr"], default="en")
        p.add_argument("--no-llm", action="store_true")
        p.add_argument("--model")
        if name == "doctor":
            p.add_argument("--binary")
            capture_opts(p)

    p = sub.add_parser("compare", help="compare a trace before and after a fix")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--capture", action="store_true",
                   help="treat before/after as program names and capture both first")
    capture_opts(p)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    out = (lambda obj: print(service.dumps(obj))) if args.json else None
    try:
        if args.cmd == "status":
            st = service.target_status()
            if out:
                out(st)
            elif st.get("reachable"):
                print(f"target {st['host']}: {st['uname']}\n  kernel: {st['kernel']}\n  tracelogger: {st['tracelogger']}")
            else:
                print(f"target not reachable: {st.get('error')}")
                return 2
        elif args.cmd == "traces":
            items = service.list_traces()
            if out:
                out(items)
            for t in items:
                print(f"{t['name']:<45} {'kev' if t['kev'] else '   '} {'txt' if t['txt'] else ''}")
        elif args.cmd == "capture":
            res = _capture(args, args.program, args.name)
            if out:
                out(res)
        elif args.cmd == "analyze":
            doc = service.analyze(args.trace)
            out(doc) if out else _print_analysis(doc)
        elif args.cmd in ("explain", "doctor"):
            path = args.trace if args.cmd == "explain" else _capture(args, args.program)["kev"]
            if args.cmd == "doctor" and not out:
                _print_analysis(service.analyze(path))
                print()
            result = service.explain(path, args.finding, args.lang, use_llm=not args.no_llm, model=args.model)
            answer = service.ask(path, args.ask, args.lang, args.model) if args.ask else None
            if out:
                out({"explain": result, "answer": answer})
            else:
                _print_explain(result)
                if answer:
                    _print_answer(answer)
        elif args.cmd == "compare":
            before, after = args.before, args.after
            if args.capture:
                before = _capture(args, before)["kev"]
                after = _capture(args, after)["kev"]
            result = service.compare(before, after)
            if out:
                out(result)
            else:
                print_report(result)
            return 0 if result["verdict"] in ("fixed", "clean") else 1
    except (CaptureError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
