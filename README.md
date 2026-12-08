# Kernel Trace Doctor

**Ask your QNX system why it missed its deadline.**

Kernel Trace Doctor reads QNX 8.0 kernel event traces (`.kev`), finds classic real-time bugs
(priority inversion, deadline misses, blocking IPC chains) with deterministic rules, and
explains them in plain language with a local LLM. Every explanation cites the trace events
it is based on, so each claim can be checked.

Built for the QNX Global Hackathon 2026 (Developer Tooling & Host Tools).

```bash
./ktd doctor priority_inversion_bug --ask "Why does my control loop jitter?"   # trace on QNX, find, explain
./ktd compare priority_inversion_bug priority_inversion_fixed --capture        # did the fix work?
```

The model runs **locally** (Ollama): no API cost, and trace data never leaves the
developer's machine. The analysis itself is deterministic; the model only puts the
detector's measured facts into words, and claims without a valid event citation are rejected.

## How it works

```
 QNX target (QEMU)            host (Windows / Linux)
 ------------------           -------------------------------------------------------------
 Bug Zoo program   --.kev-->  parser/ -> state_model/ -> detectors/ -> findings.json
 + tracelogger                                                            |
                                                   explainer/ (Ollama) <--+--> verify/
                                                   interfaces/ (CLI, web, MCP)
```

1. **Capture**: the QNX instrumented kernel (`procnto-smp-instr`) logs scheduling and IPC
   events; `tracelogger` writes them to a `.kev` file.
2. **Parse**: `parser/` turns `traceprinter` output into structured events and extracts the
   `KTD|...` markers that Bug Zoo programs emit.
3. **Model**: `state_model/` rebuilds every thread's state timeline (RUNNING, READY, SEM,
   MUTEX, SEND, REPLY, ...) with its priority.
4. **Detect**: `detectors/` applies one rule set per bug class and writes
   `findings.json` ([schema](docs/findings_schema.json)).
5. **Explain / verify**: `explainer/` and `verify/` turn findings into explanations and
   before/after comparisons.
6. **Use**: `capture/` runs programs on the target and brings the trace back; `ktd` (CLI),
   a web UI and an MCP server for assistants such as Claude Code sit on top.

## Results on real QNX traces

Six traces captured on QNX 8.0 in QEMU ([traces/](traces/README.md)): each buggy build gives
exactly one HIGH finding of the right type, each fixed build none.

| Scenario | Finding on the buggy build | Buggy → fixed (`ktd compare`) |
| --- | --- | --- |
| Priority inversion | `high_control` (prio 30) waits 31.16 ms for a semaphore held by `low_logger` (prio 10) while `mid_compute` (prio 20) runs 96% of that time | worst wait 31.16 → 4.09 ms |
| Deadline miss | `control_loop` misses its 5 ms deadline in 6 of 60 cycles; `telemetry_logger` (prio 25) takes the CPU | misses 6 → 0, worst response 6.05 → 1.22 ms |
| IPC chain | `client_ui` waits 12.02 ms on `MsgSend` through server A → B (budget 2 ms) | requests over budget 20 → 0, worst 12.02 → 0.01 ms |

## Repository layout

| Folder | Contents |
| --- | --- |
| `bug_zoo/` | Small QNX C programs, each with one real-time bug and its fix |
| `parser/` | traceprinter text / `.kev` → events and markers |
| `state_model/` | Per-thread state timelines and priorities |
| `detectors/` | Priority inversion, deadline miss and IPC chain detectors, CLI |
| `tests/` | Unit tests and synthetic trace fixtures |
| `traces/` | Real traces captured on the QNX target |
| `docs/` | Findings schema, sample outputs, screenshots |
| [`capture/`](capture/README.md) | Runs a program on the QNX target under `tracelogger` and copies the `.kev` back; QEMU launcher and ssh setup |
| [`explainer/`](explainer/README.md) | Plain-language explanations with a local LLM; every claim must cite events |
| [`verify/`](verify/README.md) | Before/after comparison and verdict |
| [`interfaces/`](interfaces/cli/README.md) | `ktd` CLI, [web UI](interfaces/web/README.md), [MCP server](interfaces/mcp/README.md), shared `service.py` |

## Quick start: analysis (Python 3.10+, no dependencies)

```bash
python -m detectors tests/fixtures/priority_inversion_bug.txt
python -m detectors traces/priority_inversion_bug_2026-12-08.kev --out findings.json   # .kev: source ~/qnx800/qnxsdp-env.sh first
python -m unittest discover -s tests -t .
```

## Quick start: Bug Zoo

Build on the host with the QNX SDP 8.0 toolchain (`qcc`, GCC 12.2.0), target x86_64:

```bash
source ~/qnx800/qnxsdp-env.sh     # Windows: %USERPROFILE%\qnx800\qnxsdp-env.bat
cd bug_zoo && make                # Windows: build.bat
```

Run on the QNX target (QEMU, QNX SDP 8.0 Quick Start Target Image) as root:

```bash
./run_scenario.sh priority_inversion_bug
./run_scenario.sh priority_inversion_fixed
```

See [bug_zoo/README.md](bug_zoo/README.md) for what each scenario does.

## Quick start: capture, explain and verify (`ktd`)

Host: Ubuntu 22.04 / 24.04 with the QNX SDP 8.0 in `~/qnx800` (found automatically, no need to
source `qnxsdp-env.sh`).

1. **QNX target.** Install the *QNX SDP 8.0 Quick Start Target Image for QEMU* from QNX
   Software Center, unpack it, then `capture/qemu/run_qnx.sh` (no sudo; KVM, ssh on
   `127.0.0.1:2222`) and once `capture/qemu/setup_ssh.sh`. Details: [capture/README.md](capture/README.md).
2. **Local model.** Install [Ollama](https://ollama.com) and `ollama pull qwen2.5:7b`.
   Without it, explanations fall back to the detector's own evidence.
3. **Run.**

```bash
cd bug_zoo && make && cd ..                     # build the Bug Zoo with qcc
./ktd status                                    # QNX target reachable?
./ktd doctor priority_inversion_bug --ask "Why does my control loop jitter?"
./ktd compare priority_inversion_bug priority_inversion_fixed --capture
./ktd explain priority_inversion_bug_2026-12-08 # any trace in traces/, no target needed
```

`ktd doctor` runs the program on QNX under `tracelogger`, copies the trace back, finds the
priority inversion and explains it with event citations (about 30 s, most of it the model).
`ktd compare --capture` traces both builds and prints the verdict (`FIXED`, exit code 0).
All commands: [interfaces/cli/README.md](interfaces/cli/README.md).

## Web UI

```bash
python3 -m interfaces.web        # http://127.0.0.1:8765
```

Thread-state timeline with the problem highlighted, findings, explanations and a question
box. Click an event number in an explanation to see that event on the timeline.
`http://127.0.0.1:8765/#compare` opens the before/after view. [interfaces/web/README.md](interfaces/web/README.md)

![Web UI: priority inversion on the timeline, with the answer to "Why does my control loop jitter?"](docs/img/web_analyze.png)

## Use it from Claude Code (MCP)

The repo ships `.mcp.json`. Run `claude` in the repo root, approve the `kernel-trace-doctor`
server, then ask:

> My control loop jitters. Capture priority_inversion_bug on the QNX target and tell me why.

Tools: `capture_trace`, `analyze_trace`, `explain_finding`, `compare_traces`, `list_traces`,
`target_status`. [interfaces/mcp/README.md](interfaces/mcp/README.md)

## Tested environment

| | |
| --- | --- |
| QNX | QNX SDP 8.0 (QNX OS 8.0.0), instrumented kernel `procnto-smp-instr` |
| Target | QNX SDP 8.0 Quick Start Target Image for QEMU (build 2026-09-02), x86_64, 8 vCPU, 8 GB |
| Toolchain | `qcc` with GCC 12.2.0 (`-Vgcc_ntox86_64`) |
| Host | Ubuntu 22.04, QEMU 6.2 with KVM; Windows 11 for Bug Zoo builds and analysis |
| Analysis | Python 3.10+, standard library only (tests: `python -m unittest discover -s tests -t .`) |
| Local model | Ollama with `qwen2.5:7b` (about 15 s per explanation on CPU) |

## QNX-specific technology used

- Instrumented kernel and `TraceEvent()` API: programs configure tracing, switch to wide
  events and insert user string events (`_NTO_TRACE_INSERTUSRSTREVENT`).
- `tracelogger` in daemon mode and `traceprinter`.
- Native message passing: `ChannelCreate`, `ConnectAttach`, `MsgSend`, `MsgReceive`,
  `MsgReply`, `MsgSendPulse`.
- Thread run masks (`ThreadCtl(_NTO_TCTL_RUNMASK)`), SCHED_FIFO priorities, mutex
  priority inheritance.

## License

MIT, see [LICENSE](LICENSE).
