# verify

Compares a trace before and after a fix and says whether the fix worked.

```bash
python -m verify traces/priority_inversion_bug_2026-12-08.kev traces/priority_inversion_fixed_2026-12-08.kev
./ktd compare priority_inversion_bug priority_inversion_fixed --capture   # capture both, then compare
```

```
verdict: FIXED
  - priority_inversion: gone after the fix (was high: high_control (prio 30) blocked on 'A' ...).
  - high_control worst wait for 'A': 31.16 ms -> 4.09 ms (-87%).
```

Two parts:

1. **Findings**: each finding type is `resolved`, `persisting` or `new`. Verdict: `fixed`,
   `partially fixed`, `not fixed`, `regressed` (a new finding) or `clean`.
2. **Measurements** (`verify/measure.py`): detectors only report problems, so a fixed trace
   has nothing to compare. The same timings are measured in both traces from the `KTD|`
   markers:
   - lock waits (`lock_wait` → `lock_acquired`) per thread and resource
   - periodic response times and deadline misses (`period`, `cycle_start`, `cycle_end`)
   - IPC request latency and budget violations (`ipc_begin` → `ipc_end`)

   Threads are matched by name, because pids change from run to run. Differences under 0.1 ms
   are left out of the report as scheduler noise; they stay in the JSON.

Exit code 0 when the verdict is `fixed` or `clean`, 1 otherwise, so it can gate CI.

Results on the real QEMU traces of 2026-12-08:

| Scenario | Before | After |
| --- | --- | --- |
| priority_inversion | high_control waits 31.16 ms for 'A' | 4.09 ms |
| deadline_miss | 6 of 60 cycles late, worst response 6.05 ms | 0 late, 1.22 ms |
| ipc_chain | 20 of 20 requests over the 2 ms budget, worst 12.02 ms | 0, 0.01 ms |
