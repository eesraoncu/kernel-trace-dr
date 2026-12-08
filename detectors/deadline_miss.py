"""Deadline miss: a periodic thread finishes a cycle later than its deadline.

The thread declares itself with KTD|period|name=..|period_us=..|deadline_us=.. and marks
each cycle with cycle_start / cycle_end (seq=N). Cycle N is released at
release(0) + N * period, where release(0) is the start of cycle 0.
Kernel THREAD states then show who held the CPU while the late cycle was waiting.
"""

from __future__ import annotations

from collections import defaultdict

from state_model import SystemModel

from .base import NS_PER_US, Finding, at, ms

FIX = (
    "Give the periodic thread a higher priority than every thread that can delay it "
    "(rate-monotonic order: the shorter the period, the higher the priority), or move the "
    "interfering work to a lower priority / another core."
)


def detect(model: SystemModel) -> list[Finding]:
    findings = []
    for period_marker in model.markers_of("period"):
        victim_key = period_marker.thread_key
        victim = model.thread(victim_key)
        if victim is None:
            continue
        period_ns = (period_marker.int_attr("period_us") or 0) * NS_PER_US
        deadline_ns = (period_marker.int_attr("deadline_us") or 0) * NS_PER_US or period_ns
        if period_ns <= 0:
            continue

        cycles = _cycles(model, victim_key)
        if 0 not in cycles or "start" not in cycles[0]:
            continue
        anchor = cycles[0]["start"].ts_ns

        misses = []
        for seq, marks in sorted(cycles.items()):
            if "end" not in marks:
                continue
            release = anchor + seq * period_ns
            response = marks["end"].ts_ns - release
            if response > deadline_ns:
                misses.append((seq, release, marks, response))
        if not misses:
            continue

        worst_seq, worst_release, worst_marks, worst_response = max(misses, key=lambda m: m[3])
        window_end = worst_marks["end"].ts_ns
        interferers = _interferers(model, victim, worst_release, window_end)
        main = interferers[0] if interferers else None

        evidence = [
            f"{victim.label} has a {ms(period_ns)} period and a {ms(deadline_ns)} deadline.",
            f"{len(misses)} of {len(cycles)} cycles finished late "
            f"(cycles {', '.join(str(m[0]) for m in misses[:8])}{'...' if len(misses) > 8 else ''}).",
            f"Worst: cycle {worst_seq} was released at {at(worst_release)}, started at "
            f"{at(worst_marks['start'].ts_ns)} and finished {ms(worst_response)} after release.",
        ]
        threads = [victim.as_dict()]
        refs = [worst_marks["start"].event_index, worst_marks["end"].event_index]
        if main:
            key, busy, thread = main
            evidence.append(
                f"In that window {thread.label} (prio {thread.priority}) ran {ms(busy)} "
                f"while {victim.label} (prio {victim.priority}) was waiting."
            )
            threads.append(thread.as_dict())
            refs += [iv.event_index for iv in thread.intervals_in({"RUNNING"}, worst_release, window_end)][:5]

        severity = "high" if len(misses) >= 3 or worst_response > 1.5 * deadline_ns else "medium"
        findings.append(
            Finding(
                type="deadline_miss",
                severity=severity,
                title=(
                    f"{victim.label} missed its {ms(deadline_ns)} deadline {len(misses)} time(s)"
                    + (f"; {main[2].label} took the CPU" if main else "")
                ),
                time_range_ns=(worst_release, window_end),
                threads=threads,
                event_refs=refs,
                evidence=evidence,
                suggested_fix=FIX,
                metrics={
                    "cycles": len(cycles),
                    "misses": len(misses),
                    "worst_response_ns": worst_response,
                    "deadline_ns": deadline_ns,
                    "period_ns": period_ns,
                },
            )
        )
    return findings


def _cycles(model: SystemModel, key):
    cycles = defaultdict(dict)
    for marker in model.markers_of("cycle_start", "cycle_end"):
        if marker.thread_key != key:
            continue
        seq = marker.int_attr("seq")
        if seq is None:
            continue
        cycles[seq]["start" if marker.kind == "cycle_start" else "end"] = marker
    return cycles


def _interferers(model: SystemModel, victim, start: int, end: int):
    """Other threads that ran in the window, most CPU first; higher priority ones first."""
    result = []
    for key, busy in model.running_between(start, end).items():
        if key == victim.key:
            continue
        thread = model.thread(key)
        if thread is None or thread.priority is None:
            continue
        result.append((key, busy, thread))
    if not model.has_kernel_states:
        for key, thread in model.threads.items():
            if key == victim.key or thread.priority is None:
                continue
            busy = _work_overlap(model, key, start, end)
            if busy:
                result.append((key, busy, thread))
    higher = [r for r in result if victim.priority is None or r[2].priority >= victim.priority]
    pool = higher or result
    return sorted(pool, key=lambda r: r[1], reverse=True)


def _work_overlap(model: SystemModel, key, start: int, end: int) -> int:
    total, begin = 0, None
    for marker in model.markers:
        if marker.thread_key != key:
            continue
        if marker.kind == "work_begin":
            begin = marker.ts_ns
        elif marker.kind == "work_end" and begin is not None:
            total += max(0, min(marker.ts_ns, end) - max(begin, start))
            begin = None
    return total
