# Find and fix a priority inversion on QNX in 25 minutes

**Duration:** about 25 minutes · **Level:** beginner to intermediate · **Target:** QNX SDP 8.0, x86_64 (QEMU) or any QNX 8.0 target

A high-priority thread waits for a lock. The lock's owner has low priority. A third thread,
which never touches the lock, takes the CPU. The high-priority thread now waits for a thread it
has nothing to do with. This is **priority inversion**, and it is one of the classic bugs in
real-time systems.

In this codelab you will:

1. Build a small QNX program that has this bug.
2. Capture a kernel trace of it with the QNX instrumented kernel.
3. Let Kernel Trace Doctor find the inversion and point at the exact trace events.
4. Fix it with one QNX feature: mutex priority inheritance.
5. Prove the fix with a second trace.

## What you need

- QNX SDP 8.0 installed on a Windows or Linux host (free with a QNX Everywhere license: qnx.com/getqnx)
- A QNX 8.0 target. This codelab uses the **QNX SDP 8.0 Quick Start Target Image for QEMU** (Ubuntu host). A Raspberry Pi or a QNX VM works too.
- Python 3.10 or newer on the host
- The repository: `git clone https://github.com/eesraoncu/kernel-trace-doctor`

---

## Step 1. The scenario (2 min)

The program `bug_zoo/priority_inversion/priority_inversion.c` starts three threads, all pinned
to CPU 0 so the schedule is the same on every machine:

| Thread | Priority | What it does |
| --- | --- | --- |
| `low_logger` | 10 | Takes resource **A**, works 5 ms, releases it |
| `high_control` | 30 | 1 ms later needs **A** for 0.2 ms |
| `mid_compute` | 20 | 2 ms later burns 30 ms of CPU, never touches **A** |

Resource A is protected by a **POSIX semaphore**:

```c
static sem_t lock_a;
sem_init(&lock_a, 0, 1);
```

A semaphore has no owner. When `high_control` blocks on it, the kernel has no thread to boost.
`mid_compute` (20) outranks `low_logger` (10), so it runs, and `high_control` (30) waits for
both of them.

```
time ->   0ms   1ms   2ms                                  32ms     36ms
low  10   [A....]                                           [A....]
high 30         [blocked on A ...........................................][A]
mid  20               [.............. 30 ms of CPU ..........]
```

## Step 2. Build (3 min)

Set up the QNX environment, then build both variants of every Bug Zoo scenario:

**Linux host**
```bash
source ~/qnx800/qnxsdp-env.sh
cd kernel-trace-doctor/bug_zoo
make
```

**Windows host (Command Prompt)**
```bat
%USERPROFILE%\qnx800\qnxsdp-env.bat
cd /d kernel-trace-doctor\bug_zoo
build.bat
```

You get `build/x86_64/priority_inversion_bug` and `priority_inversion_fixed`. They come from the
same source file; `-DKTD_FIXED` switches the lock type.

## Step 3. Capture a kernel trace (5 min)

Copy the binaries and `run_scenario.sh` to the target, for example over SSH:

```bash
scp build/x86_64/priority_inversion_* run_scenario.sh root@<target-ip>:/tmp/
```

On the target, as root:

```bash
cd /tmp
chmod +x run_scenario.sh priority_inversion_*
./run_scenario.sh priority_inversion_bug
```

What happens:

- `tracelogger -d1 -w` starts in **daemon mode** and waits.
- The program calls `TraceEvent()` itself to select all event classes, switch to wide events and
  start tracing (see `bug_zoo/common/ktd_common.h`). QNX 8.0 ships only the instrumented kernel,
  so no extra setup is needed.
- Every thread also writes **markers** into the trace with
  `TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, ...)`, for example `KTD|lock_wait|res=A|pid=..|tid=..`.
- The script saves `/tmp/priority_inversion_bug.kev` and its text form from `traceprinter`.

Copy both files back to the host:

```bash
scp root@<target-ip>:/tmp/priority_inversion_bug.* traces/
```

## Step 4. Look at the raw trace (2 min)

```bash
head -40 traces/priority_inversion_bug.txt
```

You will see hundreds of lines like:

```
t:0x0a3e1f20 CPU:00 THREAD  :THREADY      pid:4100 tid:2 priority:10
t:0x0a3e2b10 CPU:00 THREAD  :THRUNNING    pid:4100 tid:3 priority:20
t:0x0a3e2c04 CPU:00 THREAD  :THSEM        pid:4100 tid:4 priority:30
```

Everything you need is in there, but the cause is spread over thousands of events. The
System Profiler in the QNX Toolkit for VS Code draws this as a timeline; Kernel Trace Doctor
goes one step further and names the bug.

## Step 5. Let Kernel Trace Doctor find it (3 min)

On the host, from the repository root:

```bash
python -m detectors traces/priority_inversion_bug.txt --out findings.json
```

Output (numbers from the reference run; yours will be close):

```
[F1] HIGH priority_inversion
  high_control (prio 30) blocked on 'A' held by low_logger (prio 10) while mid_compute (prio 20) ran
  - high_control started waiting for 'A' at t=11.01 ms and got it at t=46.01 ms (35.00 ms).
  - low_logger held 'A' but ran only 4.97 ms of that wait.
  - mid_compute does not use 'A' yet ran 30.01 ms (86% of the wait), preempting the holder.
  - Happened 5 time(s) in this trace.
```

How it decided:

1. **parser/** turns the trace text into events and pulls out the `KTD|...` markers.
2. **state_model/** rebuilds each thread's states (RUNNING, READY, SEM, ...) and priority.
3. **detectors/priority_inversion.py** pairs `lock_wait` with `lock_acquired` to get each wait,
   finds who held the lock, and adds up how long a thread with a priority *between* the two ran
   during the wait. Over 30% of the wait means inversion.

`findings.json` lists the `event_refs`: the exact event numbers behind every claim, so you can
check them in the raw trace or the System Profiler.

## Step 6. Fix it with priority inheritance (3 min)

QNX mutexes support **priority inheritance**: while a lower-priority thread holds a mutex that a
higher-priority thread waits for, the kernel runs the holder at the waiter's priority. On QNX this
is the default protocol for mutexes; the fixed variant sets it explicitly:

```c
pthread_mutexattr_t attr;
pthread_mutexattr_init(&attr);
pthread_mutexattr_setprotocol(&attr, PTHREAD_PRIO_INHERIT);
pthread_mutex_init(&lock_a, &attr);
```

and uses `pthread_mutex_lock()` / `pthread_mutex_unlock()` instead of `sem_wait()` / `sem_post()`.
Now `low_logger` runs at priority 30 while `high_control` waits, so `mid_compute` cannot cut in.

## Step 7. Prove it (3 min)

On the target:

```bash
./run_scenario.sh priority_inversion_fixed
```

On the host:

```bash
python -m detectors traces/priority_inversion_fixed.txt
```

```
No findings.
```

In the trace, `high_control` now waits only for the rest of `low_logger`'s critical section
(about 4 ms instead of 35 ms), and `mid_compute` runs after both are done.

## Step 8. Try it on your own code (4 min)

Add markers around your locks and the detector works on your program too:

```c
#include "ktd_common.h"

ktd_trace_start();                 /* once, at startup */
ktd_thread_begin("my_thread", 25); /* first line of each thread */

ktd_mark("lock_wait|res=can_bus");
pthread_mutex_lock(&can_lock);
ktd_mark("lock_acquired|res=can_bus");
/* ... */
ktd_mark("lock_released|res=can_bus");
pthread_mutex_unlock(&can_lock);

ktd_trace_stop();                  /* once, before exit */
```

Two more scenarios are in the Bug Zoo, each with a bug and a fix:

- `deadline_miss`: a periodic control loop misses its 5 ms deadline because a logger has a higher
  priority. Fix: rate-monotonic priorities.
- `ipc_chain`: a client's `MsgSend` waits on a chain of two servers and blows its 2 ms budget.
  Fix: reply from a cache and refresh it with `MsgSendPulse`.

## What you learned

- Why a semaphore can cause priority inversion and a priority-inheritance mutex prevents it.
- How to make a program trace itself with `TraceEvent()` and add your own markers.
- How to capture a `.kev` trace with `tracelogger` in daemon mode and read it with `traceprinter`.
- How to get a plain-language diagnosis, with event numbers as evidence, from Kernel Trace Doctor.
