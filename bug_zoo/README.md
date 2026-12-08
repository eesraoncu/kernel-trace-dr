# Bug Zoo

Each scenario is one C file built twice: `<name>_bug` and `<name>_fixed` (`-DKTD_FIXED`).
All threads are pinned to CPU 0 so the schedule is reproducible on multi-core targets.
Programs start and stop kernel tracing themselves and emit `KTD|...` markers
(see `common/ktd_common.h`).

| Scenario | Bug | Fix | What the trace shows |
| --- | --- | --- | --- |
| `priority_inversion` | Resource guarded by a semaphore; prio 20 thread preempts the prio 10 holder while prio 30 waits | Mutex with `PTHREAD_PRIO_INHERIT` (QNX default) | High thread SEM-blocked ~35 ms vs ~4 ms |
| `deadline_miss` | 8 ms logger bursts at prio 25 preempt a 5 ms-period control loop at prio 20 | Logger at prio 10 (rate-monotonic order) | Late cycles every logger burst vs none |
| `ipc_chain` | client → server A → server B with synchronous `MsgSend`; B works 12 ms | A answers from cache, refreshes via `MsgSendPulse` | Client REPLY-blocked ~12 ms vs <0.1 ms (budget 2 ms) |

## Build

```bash
source ~/qnx800/qnxsdp-env.sh   # Windows: %USERPROFILE%\qnx800\qnxsdp-env.bat
make                            # Windows: build.bat
make ARCH=aarch64le             # Raspberry Pi and other ARM64 targets
```

Binaries land in `build/<arch>/`.

## Capture a trace (on the target, as root)

```bash
./run_scenario.sh priority_inversion_bug
```

This starts `tracelogger -d1 -w` (daemon mode, wide events), runs the program, and writes
`/tmp/<binary>.kev` plus its `traceprinter` text. Copy both into `traces/` named
`<scenario>_<bug|fixed>_<date>.kev`.

## Markers

`KTD|<kind>|key=value|...|pid=<pid>|tid=<tid>`

| Kind | Emitted by | Keys |
| --- | --- | --- |
| `scenario` | main | `name`, `variant` |
| `thread` | every worker at start | `name`, `prio` |
| `lock_wait`, `lock_acquired`, `lock_released` | lock users | `res` |
| `work_begin`, `work_end` | CPU-heavy threads | |
| `period` | periodic threads | `name`, `period_us`, `deadline_us` |
| `cycle_start`, `cycle_end` | periodic threads | `name`, `seq` |
| `ipc_begin`, `ipc_end` | IPC client | `req`, `budget_us` |
| `ipc_hop`, `ipc_work_begin`, `ipc_work_end` | IPC servers | `req`, `server` |
