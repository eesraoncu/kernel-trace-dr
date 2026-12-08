# Kernel Trace Doctor

**Ask your QNX system why it missed its deadline.**

Kernel Trace Doctor reads QNX 8.0 kernel event traces (`.kev`), finds classic real-time bugs
(priority inversion, deadline misses, blocking IPC chains) with deterministic rules, and
explains them in plain language with a local LLM. Every explanation cites the trace events
it is based on, so each claim can be checked.

Built for the QNX Global Hackathon 2026 (Developer Tooling & Host Tools).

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

## Repository layout

| Folder | Contents |
| --- | --- |
| `bug_zoo/` | Small QNX C programs, each with one real-time bug and its fix |
| `parser/` | traceprinter text / `.kev` → events and markers |
| `state_model/` | Per-thread state timelines and priorities |
| `detectors/` | Priority inversion, deadline miss and IPC chain detectors, CLI |
| `tests/` | Unit tests and synthetic trace fixtures |
| `traces/` | Real traces captured on the QNX target |
| `docs/` | Findings schema and sample outputs |
| `capture/`, `explainer/`, `verify/`, `interfaces/` | Capture automation, LLM explanations, comparisons, CLI / web / MCP |

## Quick start: analysis (Python 3.10+, no dependencies)

```bash
python -m detectors tests/fixtures/priority_inversion_bug.txt
python -m detectors traces/priority_inversion_bug.kev --out findings.json   # needs traceprinter on PATH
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
