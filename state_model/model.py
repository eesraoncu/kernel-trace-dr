"""Builds a compact model of the trace: who existed, at what priority, in which state, when.

Raw traces are far too large to hand to an LLM. This model is the abstraction the
detectors (and later the explainer) work on.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from parser import Marker, TraceData, extract_markers

ThreadKey = tuple[int, int]  # (pid, tid)

# Kernel THREAD-class events that are bookkeeping, not scheduling states.
NON_STATE_EVENTS = {"THCREATE", "THDESTROY", "THNAME"}
DEAD_STATES = {"DEAD", "DESTROY"}
BLOCKED_ON_LOCK = {"MUTEX", "SEM", "CONDVAR"}
BLOCKED_ON_IPC = {"SEND", "REPLY"}


@dataclass
class Interval:
    start_ns: int
    end_ns: int
    state: str
    cpu: int
    event_index: int

    @property
    def duration_ns(self) -> int:
        return self.end_ns - self.start_ns

    def overlap_ns(self, start_ns: int, end_ns: int) -> int:
        return max(0, min(self.end_ns, end_ns) - max(self.start_ns, start_ns))


@dataclass
class ThreadInfo:
    pid: int
    tid: int
    name: str = ""
    priority: int | None = None
    intervals: list[Interval] = field(default_factory=list)

    @property
    def key(self) -> ThreadKey:
        return (self.pid, self.tid)

    @property
    def label(self) -> str:
        return self.name or f"pid {self.pid} tid {self.tid}"

    def time_in(self, states: set[str], start_ns: int, end_ns: int) -> int:
        return sum(iv.overlap_ns(start_ns, end_ns) for iv in self.intervals if iv.state in states)

    def intervals_in(self, states: set[str], start_ns: int, end_ns: int) -> list[Interval]:
        return [
            iv for iv in self.intervals if iv.state in states and iv.overlap_ns(start_ns, end_ns) > 0
        ]

    def as_dict(self) -> dict:
        return {"pid": self.pid, "tid": self.tid, "name": self.label, "priority": self.priority}


@dataclass
class SystemModel:
    trace: TraceData
    threads: dict[ThreadKey, ThreadInfo]
    markers: list[Marker]
    process_names: dict[int, str]

    @property
    def has_kernel_states(self) -> bool:
        return any(thread.intervals for thread in self.threads.values())

    def thread(self, key: ThreadKey | None) -> ThreadInfo | None:
        if key is None:
            return None
        return self.threads.get(key)

    def markers_of(self, *kinds: str) -> list[Marker]:
        return [m for m in self.markers if m.kind in kinds]

    def running_between(self, start_ns: int, end_ns: int) -> dict[ThreadKey, int]:
        """Nanoseconds each thread spent RUNNING inside the window."""
        result: dict[ThreadKey, int] = {}
        for key, thread in self.threads.items():
            busy = thread.time_in({"RUNNING"}, start_ns, end_ns)
            if busy:
                result[key] = busy
        return result


def build_model(trace: TraceData) -> SystemModel:
    threads: dict[ThreadKey, ThreadInfo] = {}
    process_names: dict[int, str] = {}
    open_state: dict[ThreadKey, tuple[int, str, int, int]] = {}
    end_of_trace = trace.duration_ns

    def get(key: ThreadKey) -> ThreadInfo:
        if key not in threads:
            threads[key] = ThreadInfo(pid=key[0], tid=key[1])
        return threads[key]

    for event in trace.events:
        pid = event.int_field("pid")
        tid = event.int_field("tid")

        if event.cls == "PROCESS" and pid is not None and "name" in event.fields and tid is None:
            process_names[pid] = event.fields["name"]
            continue
        if pid is None or tid is None:
            continue
        if "name" in event.fields and (event.cls == "PROCESS" or event.name == "THNAME"):
            get((pid, tid)).name = event.fields["name"]
            continue
        if event.cls != "THREAD" or not event.name.startswith("TH"):
            continue
        if event.name in NON_STATE_EVENTS:
            get((pid, tid))
            continue

        key = (pid, tid)
        thread = get(key)
        priority = event.int_field("priority", "prio")
        if priority is not None:
            thread.priority = priority

        _close(open_state, threads, key, event.ts_ns)
        state = event.name[2:]
        if state not in DEAD_STATES:
            open_state[key] = (event.ts_ns, state, event.cpu, event.index)

    for key in list(open_state):
        _close(open_state, threads, key, end_of_trace)

    markers = extract_markers(trace)
    _apply_thread_markers(markers, threads, get)

    for thread in threads.values():
        thread.intervals.sort(key=lambda iv: iv.start_ns)
        if not thread.name and thread.pid in process_names and thread.tid == 1:
            thread.name = process_names[thread.pid]

    return SystemModel(trace=trace, threads=threads, markers=markers, process_names=process_names)


def _close(open_state, threads, key, ts_ns) -> None:
    if key not in open_state:
        return
    start, state, cpu, index = open_state.pop(key)
    if ts_ns > start:
        threads[key].intervals.append(Interval(start, ts_ns, state, cpu, index))


def _apply_thread_markers(markers: list[Marker], threads, get) -> None:
    """KTD|thread|name=..|prio=.. markers are the most reliable names and priorities."""
    for marker in markers:
        if marker.kind != "thread" or marker.thread_key is None:
            continue
        thread = get(marker.thread_key)
        thread.name = marker.attrs.get("name", thread.name)
        prio = marker.int_attr("prio")
        if prio is not None:
            thread.priority = prio


def group_by(items, key_fn):
    grouped = defaultdict(list)
    for item in items:
        grouped[key_fn(item)].append(item)
    return grouped
