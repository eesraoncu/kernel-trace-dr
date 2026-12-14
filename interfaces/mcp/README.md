# interfaces/mcp

MCP server, so assistants such as Claude Code can capture QNX traces, find real-time bugs,
explain them and check a fix themselves. stdio transport, protocol 2025-06-18 (also accepts
2025-03-26 and 2024-11-05), standard library only.

```bash
python3 interfaces/mcp/server.py     # or: python3 -m interfaces.mcp
```

## Tools

| Tool | What it does |
| --- | --- |
| `capture_trace` | Runs a program on the QNX target under `tracelogger`, copies the `.kev` into `traces/` and analyzes it (`program`, `args`, `mode` self/duration, `seconds`) |
| `analyze_trace` | Detectors on a trace: findings with severity, evidence, fix and `event_refs` |
| `explain_finding` | Plain-language explanation from the local model (Ollama), every claim cites events; `question` asks about the trace instead |
| `compare_traces` | Before/after: resolved / persisting / new findings, measurements, verdict |
| `list_traces` | Traces in `traces/` |
| `target_status` | QNX target reachable? kernel, tracelogger |

Every result has a readable text block and the same data as `structuredContent` (JSON).
Tool failures (target down, unknown trace) come back as `isError: true` results the
assistant can read, not as protocol errors.

Traces are given by name from `traces/` or as a path to a `.kev` / `.txt` file; other files
are refused. Program names allow only letters, digits, `_`, `-`, `.`.
The QNX SDP environment is set up automatically from `~/qnx800` (or `KTD_QNX_SDP`), so the
client does not need to source `qnxsdp-env.sh`.

## Claude Code

The repo ships a project-scoped `.mcp.json`:

```json
{ "mcpServers": { "kernel-trace-doctor": { "type": "stdio", "command": "python3", "args": ["interfaces/mcp/server.py"] } } }
```

Run `claude` in the repo root and approve the `kernel-trace-doctor` server when asked
(`claude mcp list` shows it as *Pending approval* until then). Then, for example:

> My control loop jitters. Capture priority_inversion_bug on the QNX target and tell me why.

> I switched the semaphore to a priority-inheritance mutex. Capture priority_inversion_fixed
> and compare it with the buggy trace. Did the fix work?

Claude calls `capture_trace`, `explain_finding` and `compare_traces`, and quotes the event
numbers the findings are based on.

Other MCP clients: point them at `python3 /path/to/kernel-trace-dr/interfaces/mcp/server.py`
(stdio).
