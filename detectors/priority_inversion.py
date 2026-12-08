"""Priority inversion: a high-priority thread waits for a resource held by a
low-priority thread while an unrelated medium-priority thread keeps the CPU.

Evidence sources:
  - KTD lock markers (lock_wait / lock_acquired / lock_released) give who waits and who holds.
  - Kernel THREAD states give who actually ran during the wait (falls back to KTD
    work_begin / work_end markers when the trace has no thread states).
"""

from __future__ import annotations

from collections import defaultdict

from state_model import SystemModel

from .base import NS_PER_MS, Finding, at, ms

MIN_WAIT_NS = 1 * NS_PER_MS  # shorter waits are normal lock contention
MIN_MIDDLE_SHARE = 0.30  # the middle thread must own >= 30% of the wait
HIGH_SEVERITY_WAIT_NS = 5 * NS_PER_MS

FIX = (
    "Protect the shared resource with a pthread mutex that uses priority inheritance "
    "(PTHREAD_PRIO_INHERIT, the QNX default for mutexes) instead of a semaphore, or give the "
    "holder a priority ceiling. Then the low-priority holder is boosted and the middle "
    "thread can no longer preempt it while the high-priority thread waits."
)


def detect(model: SystemModel) -> list[Finding]:
    waits = _wait_windows(model)
    holds = _hold_windows(model)
    occurrences = defaultdict(list)

    for waiter_key, resource, wait_start, wait_end, refs in waits:
        if wait_end - wait_start < MIN_WAIT_NS:
            continue
        waiter = model.thread(waiter_key)
        if waiter is None or waiter.priority is None:
            continue
        for holder_key, h_start, h_end, h_refs in holds.get(resource, []):
            if holder_key == waiter_key or h_end <= wait_start or h_start >= wait_end:
                continue
            holder = model.thread(holder_key)
            if holder is None or holder.priority is None or holder.priority >= waiter.priority:
                continue
            for middle_key, middle_ns, m_refs in _middle_runners(
                model, holder.priority, waiter.priority, wait_start, wait_end
            ):
                if middle_ns < MIN_MIDDLE_SHARE * (wait_end - wait_start):
                    continue
                holder_ran = _run_time(model, holder_key, wait_start, wait_end)
                occurrences[(waiter_key, holder_key, middle_key, resource)].append(
                    {
                        "start": wait_start,
                        "end": wait_end,
                        "middle_ns": middle_ns,
                        "holder_ran_ns": holder_ran,
                        "refs": refs + h_refs + m_refs,
                    }
                )

    findings = []
    for (waiter_key, holder_key, middle_key, resource), occ in occurrences.items():
        worst = max(occ, key=lambda o: o["end"] - o["start"])
        wait = worst["end"] - worst["start"]
        waiter, holder, middle = (model.thread(k) for k in (waiter_key, holder_key, middle_key))
        findings.append(
            Finding(
                type="priority_inversion",
                severity="high" if wait >= HIGH_SEVERITY_WAIT_NS else "medium",
                title=(
                    f"{waiter.label} (prio {waiter.priority}) blocked on '{resource}' held by "
                    f"{holder.label} (prio {holder.priority}) while {middle.label} "
                    f"(prio {middle.priority}) ran"
                ),
                time_range_ns=(worst["start"], worst["end"]),
                threads=[waiter.as_dict(), holder.as_dict(), middle.as_dict()],
                event_refs=worst["refs"],
                evidence=[
                    f"{waiter.label} started waiting for '{resource}' at {at(worst['start'])} "
                    f"and got it at {at(worst['end'])} ({ms(wait)}).",
                    (
                        f"{holder.label} held '{resource}' but ran only "
                        f"{ms(worst['holder_ran_ns'])} of that wait."
                        if model.has_kernel_states
                        else f"{holder.label} held '{resource}' during that wait."
                    ),
                    f"{middle.label} does not use '{resource}' yet ran {ms(worst['middle_ns'])} "
                    f"({100 * worst['middle_ns'] / wait:.0f}% of the wait), preempting the holder.",
                    f"Happened {len(occ)} time(s) in this trace.",
                ],
                suggested_fix=FIX,
                metrics={
                    "occurrences": len(occ),
                    "worst_wait_ns": wait,
                    "total_wait_ns": sum(o["end"] - o["start"] for o in occ),
                    "resource": resource,
                },
            )
        )
    return findings


def _wait_windows(model: SystemModel):
    """(waiter, resource, start, end, refs) from lock_wait -> lock_acquired pairs."""
    open_waits = {}
    windows = []
    for marker in model.markers_of("lock_wait", "lock_acquired"):
        key = (marker.thread_key, marker.attrs.get("res", "?"))
        if marker.kind == "lock_wait":
            open_waits[key] = marker
        elif key in open_waits:
            start = open_waits.pop(key)
            windows.append((key[0], key[1], start.ts_ns, marker.ts_ns, [start.event_index, marker.event_index]))
    return windows


def _hold_windows(model: SystemModel):
    """resource -> [(holder, start, end, refs)] from lock_acquired -> lock_released pairs."""
    open_holds = {}
    holds = defaultdict(list)
    end_of_trace = model.trace.duration_ns
    for marker in model.markers_of("lock_acquired", "lock_released"):
        key = (marker.thread_key, marker.attrs.get("res", "?"))
        if marker.kind == "lock_acquired":
            open_holds[key] = marker
        elif key in open_holds:
            start = open_holds.pop(key)
            holds[key[1]].append((key[0], start.ts_ns, marker.ts_ns, [start.event_index, marker.event_index]))
    for (holder, resource), start in open_holds.items():
        holds[resource].append((holder, start.ts_ns, end_of_trace, [start.event_index]))
    return holds


def _middle_runners(model: SystemModel, low_prio: int, high_prio: int, start: int, end: int):
    """Threads with low_prio < prio < high_prio and how long they ran in [start, end]."""
    result = []
    for key, thread in model.threads.items():
        if thread.priority is None or not (low_prio < thread.priority < high_prio):
            continue
        busy = _run_time(model, key, start, end)
        if busy:
            refs = [iv.event_index for iv in thread.intervals_in({"RUNNING"}, start, end)][:5]
            refs += [m.event_index for m in _work_markers(model, key, start, end)][:2]
            result.append((key, busy, refs))
    return result


def _run_time(model: SystemModel, key, start: int, end: int) -> int:
    thread = model.thread(key)
    if thread is not None and thread.intervals:
        return thread.time_in({"RUNNING"}, start, end)
    # No kernel states: approximate with the thread's own work_begin/work_end markers.
    total = 0
    begin = None
    for marker in model.markers:
        if marker.thread_key != key:
            continue
        if marker.kind == "work_begin":
            begin = marker.ts_ns
        elif marker.kind == "work_end" and begin is not None:
            total += max(0, min(marker.ts_ns, end) - max(begin, start))
            begin = None
    return total


def _work_markers(model: SystemModel, key, start: int, end: int):
    return [
        m
        for m in model.markers
        if m.thread_key == key and m.kind in ("work_begin", "work_end") and start <= m.ts_ns <= end
    ]
