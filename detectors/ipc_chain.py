"""IPC blocking chain: a client's synchronous MsgSend waits on a chain of servers,
and the end-to-end latency exceeds the client's budget.

Markers per request (req=N):
  client : ipc_begin (budget_us) ... ipc_end
  servers: ipc_hop (server=A), ipc_hop (server=B), ipc_work_begin / ipc_work_end
Kernel THREAD states add how long the client sat SEND/REPLY-blocked.
"""

from __future__ import annotations

from collections import defaultdict

from state_model import SystemModel
from state_model.model import BLOCKED_ON_IPC

from .base import NS_PER_US, Finding, at, ms

FIX = (
    "Take the slow server off the client's critical path: answer from a cache and refresh it "
    "asynchronously (MsgSendPulse to the slow server instead of a blocking MsgSend), or split "
    "the slow work so the server can reply first."
)


def detect(model: SystemModel) -> list[Finding]:
    requests = defaultdict(lambda: {"hops": [], "work": {}})
    for marker in model.markers_of("ipc_begin", "ipc_end", "ipc_hop", "ipc_work_begin", "ipc_work_end"):
        req = marker.int_attr("req")
        if req is None:
            continue
        entry = requests[req]
        if marker.kind == "ipc_begin":
            entry["begin"] = marker
        elif marker.kind == "ipc_end":
            entry["end"] = marker
        elif marker.kind == "ipc_hop":
            entry["hops"].append(marker)
        else:
            server = marker.attrs.get("server", "?")
            entry["work"].setdefault(server, {})[marker.kind] = marker

    violations = defaultdict(list)
    totals = defaultdict(int)
    for req, entry in sorted(requests.items()):
        begin, end = entry.get("begin"), entry.get("end")
        if begin is None or end is None:
            continue
        budget_ns = (begin.int_attr("budget_us") or 0) * NS_PER_US
        latency = end.ts_ns - begin.ts_ns
        path = tuple(h.attrs.get("server", "?") for h in sorted(entry["hops"], key=lambda h: h.ts_ns))
        group = (begin.thread_key, path)
        totals[group] += 1
        if budget_ns and latency > budget_ns:
            violations[group].append((req, latency, budget_ns, entry))

    findings = []
    for (client_key, path), items in violations.items():
        client = model.thread(client_key)
        if client is None:
            continue
        req, latency, budget_ns, entry = max(items, key=lambda i: i[1])
        begin, end = entry["begin"], entry["end"]
        segments = _segments(model, entry)
        bottleneck = max(segments, key=lambda s: s[1]) if segments else None

        chain_threads = [client.as_dict()]
        for hop in sorted(entry["hops"], key=lambda h: h.ts_ns):
            thread = model.thread(hop.thread_key)
            if thread is not None and thread.as_dict() not in chain_threads:
                chain_threads.append(thread.as_dict())

        evidence = [
            f"{client.label} sends request {req} through "
            f"{' -> '.join(['client'] + list(path))} and must get an answer in {ms(budget_ns)}.",
            f"{len(items)} of {totals[(client_key, path)]} requests exceeded the budget; "
            f"worst was request {req}: {ms(latency)} ({at(begin.ts_ns)} to {at(end.ts_ns)}).",
        ]
        blocked = client.time_in(BLOCKED_ON_IPC, begin.ts_ns, end.ts_ns)
        if blocked:
            evidence.append(f"{client.label} was SEND/REPLY-blocked for {ms(blocked)} of it.")
        if bottleneck:
            evidence.append(f"Largest share: {bottleneck[0]} took {ms(bottleneck[1])}.")

        refs = [begin.event_index, end.event_index] + [h.event_index for h in entry["hops"]]
        for work in entry["work"].values():
            refs += [m.event_index for m in work.values()]

        findings.append(
            Finding(
                type="ipc_chain",
                severity="high" if latency > 2 * budget_ns else "medium",
                title=(
                    f"{client.label} waits {ms(latency)} on {' -> '.join(path)} "
                    f"(budget {ms(budget_ns)})"
                ),
                time_range_ns=(begin.ts_ns, end.ts_ns),
                threads=chain_threads,
                event_refs=refs,
                evidence=evidence,
                suggested_fix=FIX,
                metrics={
                    "requests": totals[(client_key, path)],
                    "violations": len(items),
                    "worst_latency_ns": latency,
                    "budget_ns": budget_ns,
                    "chain": list(path),
                    "segments_ns": {name: dur for name, dur in segments},
                },
            )
        )
    return findings


def _segments(model: SystemModel, entry) -> list[tuple[str, int]]:
    """Splits one request's latency into named pieces along the chain."""
    points = [("client sends", entry["begin"].ts_ns)]
    for hop in sorted(entry["hops"], key=lambda h: h.ts_ns):
        points.append((f"server {hop.attrs.get('server', '?')} receives", hop.ts_ns))
    for server, work in entry["work"].items():
        if "ipc_work_begin" in work:
            points.append((f"server {server} starts work", work["ipc_work_begin"].ts_ns))
        if "ipc_work_end" in work:
            points.append((f"server {server} finishes work", work["ipc_work_end"].ts_ns))
    points.append(("client gets reply", entry["end"].ts_ns))
    points = [p for p in points if p[1] <= entry["end"].ts_ns]
    points.sort(key=lambda p: p[1])
    return [
        (f"{a[0]} -> {b[0]}", b[1] - a[1]) for a, b in zip(points, points[1:]) if b[1] > a[1]
    ]
