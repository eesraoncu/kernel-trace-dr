# Traces

Real kernel traces captured on the QNX target with `bug_zoo/run_scenario.sh`.

Naming: `<scenario>_<bug|fixed>_<YYYY-MM-DD>.kev` plus the matching `.txt` from `traceprinter`.
For each file note the target, the tracelogger command and any program parameters below.

| File | Target | Command | Notes |
| --- | --- | --- | --- |
| `priority_inversion_bug_2026-12-08.kev` | QEMU x86_64, QNX 8.0.0 (`procnto-smp-instr`), 8 vCPU, 8 GB | `tracelogger -d1 -w -n 0 -f /tmp/priority_inversion_bug.kev` via `run_scenario.sh priority_inversion_bug` | 1 HIGH finding |
| `priority_inversion_fixed_2026-12-08.kev` | QEMU x86_64, QNX 8.0.0 (`procnto-smp-instr`), 8 vCPU, 8 GB | `tracelogger -d1 -w -n 0 -f /tmp/priority_inversion_fixed.kev` via `run_scenario.sh priority_inversion_fixed` | no findings |
| `deadline_miss_bug_2026-12-08.kev` | QEMU x86_64, QNX 8.0.0 (`procnto-smp-instr`), 8 vCPU, 8 GB | `tracelogger -d1 -w -n 0 -f /tmp/deadline_miss_bug.kev` via `run_scenario.sh deadline_miss_bug` | 1 HIGH finding |
| `deadline_miss_fixed_2026-12-08.kev` | QEMU x86_64, QNX 8.0.0 (`procnto-smp-instr`), 8 vCPU, 8 GB | `tracelogger -d1 -w -n 0 -f /tmp/deadline_miss_fixed.kev` via `run_scenario.sh deadline_miss_fixed` | no findings |
| `ipc_chain_bug_2026-12-08.kev` | QEMU x86_64, QNX 8.0.0 (`procnto-smp-instr`), 8 vCPU, 8 GB | `tracelogger -d1 -w -n 0 -f /tmp/ipc_chain_bug.kev` via `run_scenario.sh ipc_chain_bug` | 1 HIGH finding |
| `ipc_chain_fixed_2026-12-08.kev` | QEMU x86_64, QNX 8.0.0 (`procnto-smp-instr`), 8 vCPU, 8 GB | `tracelogger -d1 -w -n 0 -f /tmp/ipc_chain_fixed.kev` via `run_scenario.sh ipc_chain_fixed` | no findings |

Captured on 2026-12-08 by Mustafa on the QNX SDP 8.0 Quick Start image for QEMU
(`qnx_sdp8.0_qemu_quickstart_20260902`), binaries built on the Ubuntu host with
`qcc -Vgcc_ntox86_64` (GCC 12.2.0) from `bug_zoo/` (`make`). No program parameters.
`.txt` files are `traceprinter -f <file>.kev` output from the host SDP (the target image has
no `traceprinter`).
