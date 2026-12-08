"""Timing measurements taken from KTD markers, the same way in every trace.

Detectors only report problems, so a fixed trace has no findings to compare with.
These measurements exist in both traces and give the before/after numbers.
Threads are matched by name: pids change from run to run.
"""

from __future__ import annotations

from collections import defaultdict
from statistics import mean

from state_model import SystemModel

NS_PER_US = 1000


def _name(model: SystemModel, key) -> str:
    thread = model.thread(key)
    return thread.label if thread else f"tid {key[1] if key else '?'}"


def _prio(model: SystemModel, key):
    thread = model.thread(key)
    return thread.priority if thread else None


def lock_waits(model: SystemModel) -> list[dict]:
    """lock_wait -> lock_acquired, per thread and resource."""
    pending: dict[tuple, int] = {}
    waits: dict[tuple, list[int]] = defaultdict(list)
    for m in model.markers_of("lock_wait", "lock_acquired"):
        res = m.attrs.get("res", "?")
        slot = (m.thread_key, res)
        if m.kind == "lock_wait":
            pending[slot] = m.ts_ns
        elif slot in pending:
            waits[slot].append(m.ts_ns - pending.pop(slot))
    out = []
    for (key, res), values in waits.items():
        out.append({
            "thread": _name(model, key),
            "priority": _prio(model, key),
            "resource": res,
            "count": len(values),
            "max_ns": max(values),
            "mean_ns": int(mean(values)),
            "total_ns": sum(values),
        })
    return sorted(out, key=lambda w: (-(w["priority"] or 0), w["resource"]))


def periodic(model: SystemModel) -> list[dict]:
    """Cycle response times of periodic threads (release = cycle 0 start + seq * period)."""
    out = []
    for pm in model.markers_of("period"):
        key = pm.thread_key
        period_ns = (pm.int_attr("period_us") or 0) * NS_PER_US
        deadline_ns = (pm.int_attr("deadline_us") or 0) * NS_PER_US or period_ns
        if period_ns <= 0:
            continue
        cycles: dict[int, dict] = defaultdict(dict)
        for m in model.markers_of("cycle_start", "cycle_end"):
            seq = m.int_attr("seq")
            if m.thread_key == key and seq is not None:
                cycles[seq][m.kind] = m.ts_ns
        if "cycle_start" not in cycles.get(0, {}):
            continue
        anchor = cycles[0]["cycle_start"]
        responses = [c["cycle_end"] - (anchor + seq * period_ns)
                     for seq, c in sorted(cycles.items()) if "cycle_end" in c]
        if not responses:
            continue
        out.append({
            "thread": pm.attrs.get("name") or _name(model, key),
            "priority": _prio(model, key),
            "period_ns": period_ns,
            "deadline_ns": deadline_ns,
            "cycles": len(responses),
            "misses": sum(r > deadline_ns for r in responses),
            "worst_response_ns": max(responses),
            "mean_response_ns": int(mean(responses)),
        })
    return out


def ipc_requests(model: SystemModel) -> list[dict]:
    """ipc_begin -> ipc_end latency per client thread."""
    begins: dict[tuple, object] = {}
    per_client: dict = defaultdict(lambda: {"lat": [], "budget": 0})
    for m in model.markers_of("ipc_begin", "ipc_end"):
        slot = (m.thread_key, m.attrs.get("req"))
        if m.kind == "ipc_begin":
            begins[slot] = m
        elif slot in begins:
            b = begins.pop(slot)
            entry = per_client[m.thread_key]
            entry["lat"].append(m.ts_ns - b.ts_ns)
            entry["budget"] = (b.int_attr("budget_us") or 0) * NS_PER_US
    out = []
    for key, entry in per_client.items():
        lat, budget = entry["lat"], entry["budget"]
        out.append({
            "thread": _name(model, key),
            "priority": _prio(model, key),
            "requests": len(lat),
            "budget_ns": budget,
            "violations": sum(v > budget for v in lat) if budget else 0,
            "worst_latency_ns": max(lat),
            "mean_latency_ns": int(mean(lat)),
        })
    return out


def measure(model: SystemModel) -> dict:
    return {
        "lock_waits": lock_waits(model),
        "periodic": periodic(model),
        "ipc": ipc_requests(model),
    }
