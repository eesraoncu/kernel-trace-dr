"""Kernel Trace Doctor MCP server (stdio, standard library only).

Lets an assistant such as Claude Code capture QNX kernel traces, find real-time bugs,
explain them and verify a fix:

    python3 interfaces/mcp/server.py          # or: python3 -m interfaces.mcp

Protocol: Model Context Protocol over stdio, newline-delimited JSON-RPC 2.0. Only JSON-RPC
goes to stdout; logs go to stderr.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

if __package__ in (None, ""):  # run as a script: make the repo importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from capture import CaptureError  # noqa: E402
from interfaces import service  # noqa: E402

SERVER_INFO = {"name": "kernel-trace-doctor", "title": "Kernel Trace Doctor", "version": "0.1.0"}
SUPPORTED_VERSIONS = ["2025-06-18", "2025-03-26", "2024-11-05"]

INSTRUCTIONS = """Kernel Trace Doctor analyzes QNX 8.0 kernel event traces (.kev) for real-time bugs:
priority inversion, deadline misses and blocking IPC chains.
Typical flow: target_status -> capture_trace(program) -> explain_finding(trace) ->
after a fix, capture the fixed build and compare_traces(before, after).
Traces are named by file name in the repo's traces/ folder (list_traces). Findings cite trace
event numbers (event_refs); quote them when you report a finding."""

TRACE_ARG = {"type": "string", "description": "Trace name from list_traces (e.g. priority_inversion_bug_2026-12-08), "
             "or a path to a .kev / traceprinter .txt file"}

TOOLS = [
    {
        "name": "list_traces",
        "title": "List traces",
        "description": "List the kernel traces available in traces/ (a .kev and/or its traceprinter .txt).",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "target_status",
        "title": "QNX target status",
        "description": "Check that the QNX target (QEMU) is reachable over ssh and has tracelogger and the "
                       "instrumented kernel.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": True},
    },
    {
        "name": "capture_trace",
        "title": "Capture a kernel trace on QNX",
        "description": "Run a program on the QNX target under tracelogger, copy the .kev back into traces/ "
                       "and analyze it. Bug Zoo programs: priority_inversion_bug/_fixed, deadline_miss_bug/_fixed, "
                       "ipc_chain_bug/_fixed. Use mode='duration' for programs that do not start tracing "
                       "themselves.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "program": {"type": "string", "description": "Program name on the target or in bug_zoo/build/x86_64"},
                "args": {"type": "array", "items": {"type": "string"}, "description": "Program arguments"},
                "mode": {"type": "string", "enum": ["self", "duration"], "default": "self"},
                "seconds": {"type": "number", "minimum": 0.1, "maximum": 30, "default": 1,
                            "description": "Trace length in duration mode"},
            },
            "required": ["program"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False,
                        "openWorldHint": True},
    },
    {
        "name": "analyze_trace",
        "title": "Find real-time bugs in a trace",
        "description": "Run the deterministic detectors (priority inversion, deadline miss, IPC chain) on a trace. "
                       "Returns findings with severity, threads, evidence measured from the trace, a suggested "
                       "fix and the event numbers (event_refs) backing each finding.",
        "inputSchema": {"type": "object", "properties": {"trace": TRACE_ARG}, "required": ["trace"],
                        "additionalProperties": False},
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "explain_finding",
        "title": "Explain a finding in plain language",
        "description": "Explain findings with the local model (Ollama): every claim cites trace events and uncited "
                       "claims are rejected. Give 'question' to ask about the trace instead, e.g. "
                       "'Why does my control loop jitter?'. Takes ~15 s per finding on CPU.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "trace": TRACE_ARG,
                "finding_id": {"type": "string", "description": "e.g. F1; default: all findings"},
                "question": {"type": "string", "description": "Free question about the trace"},
                "lang": {"type": "string", "enum": ["en", "tr"], "default": "en"},
                "use_llm": {"type": "boolean", "default": True,
                            "description": "false: deterministic text from the detector evidence"},
            },
            "required": ["trace"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
    {
        "name": "compare_traces",
        "title": "Before/after comparison",
        "description": "Compare a trace before and after a fix: which findings are resolved, persisting or new, "
                       "the same timings measured in both traces, and a verdict (fixed, partially fixed, "
                       "not fixed, regressed, clean).",
        "inputSchema": {
            "type": "object",
            "properties": {"before": TRACE_ARG, "after": TRACE_ARG},
            "required": ["before", "after"],
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    },
]


# ----------------------------------------------------------------------------- tool implementations

class ToolError(Exception):
    """Reported to the model as a tool result with isError=true."""


def _trace(value) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ToolError("'trace' is required (see list_traces)")
    p = Path(value).expanduser()
    if p.is_file():
        # an explicit path: only kernel traces, never arbitrary files
        if p.suffix not in (".kev", ".txt"):
            raise ToolError("only .kev or traceprinter .txt files can be analyzed")
        return str(p.resolve())
    try:
        if "/" in value or "\\" in value:
            raise FileNotFoundError(value)
        return str(service.resolve_trace(value))  # a name in traces/
    except FileNotFoundError:
        names = ", ".join(t["name"] for t in service.list_traces())
        raise ToolError(f"trace not found: {value}. Available: {names}") from None


def _ms(ns) -> str:
    return f"{ns / 1e6:.2f} ms"


def _findings_text(doc: dict) -> str:
    s = doc["summary"]
    lines = [f"{doc['trace_file']}: {s['events']} events, {s['threads']} threads, {_ms(s['duration_ns'])}."]
    if not doc["findings"]:
        lines.append("No real-time problems found (checked priority inversion, deadline miss, IPC chain).")
    for f in doc["findings"]:
        lines.append(f"\n[{f['id']}] {f['severity'].upper()} {f['type']}: {f['title']}")
        lines += [f"  - {e}" for e in f["evidence"]]
        lines.append(f"  fix: {f['suggested_fix']}")
        lines.append(f"  events: {', '.join('#' + str(r) for r in f['event_refs'])}")
    return "\n".join(lines)


def _compact(doc: dict) -> dict:
    """Findings without the per-thread measurement tables (keeps the result small)."""
    return {k: v for k, v in doc.items() if k != "measurements"}


def tool_list_traces(_args):
    items = service.list_traces()
    return "\n".join(t["name"] for t in items) or "No traces yet.", {"traces": items}


def tool_target_status(_args):
    st = service.target_status()
    if st.get("reachable"):
        text = f"QNX target reachable: {st['uname']} (kernel {st['kernel']}, tracelogger {st['tracelogger']})."
    else:
        text = f"QNX target not reachable: {st.get('error')}. Start it with capture/qemu/run_qnx.sh."
    return text, st


def tool_capture_trace(args):
    program = args.get("program")
    if not isinstance(program, str) or not program or not all(c.isalnum() or c in "_-." for c in program):
        raise ToolError("'program' must be a plain program name (letters, digits, _ - .)")
    mode = args.get("mode", "self")
    if mode not in ("self", "duration"):
        raise ToolError("mode must be 'self' or 'duration'")
    seconds = float(args.get("seconds", 1.0))
    if not 0.1 <= seconds <= 30:
        raise ToolError("seconds must be between 0.1 and 30")
    prog_args = [str(a) for a in args.get("args", [])]
    try:
        res = service.capture(program, args=prog_args, mode=mode, seconds=seconds)
    except CaptureError as exc:
        raise ToolError(f"capture failed: {exc}") from None
    name = Path(res["kev"]).stem
    doc = service.analyze(res["kev"])
    text = (f"Captured trace '{name}' on QNX ({res['size_bytes'] // 1024} KiB) with `{res['tracelogger']}`.\n\n"
            + _findings_text(doc))
    return text, {"trace": name, "capture": res, "analysis": _compact(doc)}


def tool_analyze_trace(args):
    doc = service.analyze(_trace(args.get("trace")))
    return _findings_text(doc), _compact(doc)


def tool_explain_finding(args):
    path = _trace(args.get("trace"))
    lang = args.get("lang", "en") if args.get("lang") in ("en", "tr") else "en"
    question = (args.get("question") or "").strip()
    if question:
        r = service.ask(path, question[:500], lang)
        lines = [r["answer"]] + [f"  - {c['text']} [{', '.join('#' + str(e) for e in c['event_refs'])}]"
                                 for c in r["claims"]]
        if r.get("rejected_claims"):
            lines.append(f"({len(r['rejected_claims'])} uncited claim(s) rejected)")
        return "\n".join(lines), r
    r = service.explain(path, args.get("finding_id"), lang, use_llm=args.get("use_llm", True) is not False)
    if not r["explanations"]:
        return "No findings to explain in this trace.", r
    lines = []
    for e in r["explanations"]:
        lines.append(f"[{e['finding_id']}] {e['headline']}")
        lines.append(e["summary"])
        lines += [f"  - {c['text']} [{', '.join('#' + str(x) for x in c['event_refs'])}]" for c in e["claims"]]
        lines.append(f"  fix: {e['fix']}")
        src = f"local model {e['model']}" if e["source"] == "llm" else f"detector evidence ({e.get('fallback_reason', 'no model')})"
        lines.append(f"  (source: {src}; {len(e['rejected_claims'])} uncited claim(s) rejected)\n")
    return "\n".join(lines).rstrip(), r


def tool_compare_traces(args):
    r = service.compare(_trace(args.get("before")), _trace(args.get("after")))
    lines = [f"Verdict: {r['verdict'].upper()} ({r['before']['trace_file']} -> {r['after']['trace_file']})"]
    lines += [f"  warning: {w}" for w in r["warnings"]]
    lines += [f"  - {s}" for s in r["summary"]]
    return "\n".join(lines), r


HANDLERS = {
    "list_traces": tool_list_traces,
    "target_status": tool_target_status,
    "capture_trace": tool_capture_trace,
    "analyze_trace": tool_analyze_trace,
    "explain_finding": tool_explain_finding,
    "compare_traces": tool_compare_traces,
}


# ----------------------------------------------------------------------------- JSON-RPC

class RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


def call_tool(params: dict) -> dict:
    name = params.get("name")
    if name not in HANDLERS:
        raise RpcError(-32602, f"Unknown tool: {name}")
    args = params.get("arguments") or {}
    if not isinstance(args, dict):
        raise RpcError(-32602, "arguments must be an object")
    try:
        text, data = HANDLERS[name](args)
    except ToolError as exc:
        return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    except Exception as exc:  # noqa: BLE001 - a failing tool must not kill the server
        traceback.print_exc(file=sys.stderr)
        return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True}
    structured = data if isinstance(data, dict) else {"result": data}
    return {
        "content": [{"type": "text", "text": text},
                    {"type": "text", "text": json.dumps(structured, ensure_ascii=False)}],
        "structuredContent": structured,
        "isError": False,
    }


def handle(msg: dict) -> dict | None:
    """Handle one JSON-RPC message; returns the response, or None for notifications."""
    method, msg_id = msg.get("method"), msg.get("id")
    is_request = "id" in msg and method is not None
    try:
        if method == "initialize":
            requested = (msg.get("params") or {}).get("protocolVersion")
            version = requested if requested in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
            result = {"protocolVersion": version, "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": SERVER_INFO, "instructions": INSTRUCTIONS}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            result = call_tool(msg.get("params") or {})
        elif method and method.startswith("notifications/"):
            return None
        else:
            raise RpcError(-32601, f"Method not found: {method}")
    except RpcError as exc:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": exc.code, "message": str(exc)}} if is_request else None
    return {"jsonrpc": "2.0", "id": msg_id, "result": result} if is_request else None


def serve(stdin=None, stdout=None) -> None:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if not isinstance(msg, dict):
                response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
            else:
                response = handle(msg)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()


def main() -> int:
    # Anything printed by mistake must not corrupt the protocol stream.
    real_stdout = sys.stdout
    sys.stdout = sys.stderr
    print(f"kernel-trace-doctor MCP server ready (tools: {', '.join(HANDLERS)})", file=sys.stderr)
    serve(sys.stdin, real_stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
