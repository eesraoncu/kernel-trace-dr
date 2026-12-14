"""Command line entry point.

    python -m explainer findings.json
    python -m explainer findings.json --trace traces/priority_inversion_bug.kev --lang tr
    python -m explainer findings.json --ask "Why does my control loop jitter?"
"""

from __future__ import annotations

import argparse
import json
import sys

from .explain import ask, default_client, explain_findings
from .ollama_client import DEFAULT_MODEL


def _print_explanation(exp: dict) -> None:
    print(f"\n[{exp['finding_id']}] {exp['severity'].upper()} {exp['type']}  ({exp['source']})")
    print(f"  {exp['headline']}")
    print(f"  {exp['summary']}")
    for claim in exp["claims"]:
        refs = ", ".join(f"#{r}" for r in claim["event_refs"])
        flag = "  [unverified numbers]" if claim.get("unverified_numbers") else ""
        print(f"  - {claim['text']}  [{refs}]{flag}")
    print(f"  fix: {exp['fix']}")
    if exp["rejected_claims"]:
        print(f"  ({len(exp['rejected_claims'])} uncited claim(s) rejected)")
    if exp.get("fallback_reason"):
        print(f"  (LLM not used: {exp['fallback_reason']})")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m explainer", description=__doc__.splitlines()[0])
    ap.add_argument("findings", help="findings JSON from python -m detectors --out")
    ap.add_argument("--trace", help=".kev or traceprinter text, to give the model the cited events")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"Ollama model (default {DEFAULT_MODEL})")
    ap.add_argument("--lang", default="en", choices=["en", "tr"])
    ap.add_argument("--finding", help="explain only this finding id, e.g. F1")
    ap.add_argument("--ask", help="ask a free question about the trace")
    ap.add_argument("--no-llm", action="store_true", help="template explanations only")
    ap.add_argument("--out", help="write JSON to this file")
    ap.add_argument("--json", action="store_true", help="print JSON")
    args = ap.parse_args(argv)

    with open(args.findings, encoding="utf-8") as fh:
        doc = json.load(fh)

    client = None if args.no_llm else default_client(args.model)
    if client is None and not args.no_llm:
        print(f"warning: Ollama not reachable, using template explanations", file=sys.stderr)

    if args.ask:
        if client is None:
            print("error: --ask needs Ollama", file=sys.stderr)
            return 2
        result = ask(args.ask, doc, client, args.trace, args.lang)
    else:
        result = explain_findings(doc, client, args.trace, args.lang, args.finding)

    text = json.dumps(result, indent=2, ensure_ascii=False)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    if args.json:
        print(text)
    elif args.ask:
        print(result["answer"])
        for claim in result["claims"]:
            print(f"  - {claim['text']}  [{', '.join(f'#{r}' for r in claim['event_refs'])}]")
    else:
        print(result["trace_file"])
        for exp in result["explanations"]:
            _print_explanation(exp)
    return 0


if __name__ == "__main__":
    sys.exit(main())
