"""Before/after comparison of two traces (buggy vs. fixed build)."""

from __future__ import annotations

from pathlib import Path

from detectors.runner import analyze_model
from parser import load_trace
from state_model import build_model

from .measure import measure


def analyze_with_measurements(path: str | Path) -> dict:
    model = build_model(load_trace(path))
    doc = analyze_model(model, Path(path).name)
    doc["measurements"] = measure(model)
    return doc


def _ms(ns: int | None) -> str:
    return "-" if ns is None else f"{ns / 1e6:.2f} ms"


def _metric_rows(before: dict, after: dict) -> list[dict]:
    """Pair measurements by thread name (and resource) and list the key numbers."""
    rows = []

    def index(items, *fields):
        return {tuple(item[f] for f in fields): item for item in items}

    specs = [
        ("lock_waits", ("thread", "resource"), [
            ("max_ns", "worst wait for '{resource}'", "ns"),
            ("mean_ns", "mean wait for '{resource}'", "ns"),
        ]),
        ("periodic", ("thread",), [
            ("misses", "deadline misses ({cycles} cycles)", "count"),
            ("worst_response_ns", "worst response (deadline {deadline})", "ns"),
        ]),
        ("ipc", ("thread",), [
            ("violations", "requests over budget ({requests} requests)", "count"),
            ("worst_latency_ns", "worst request latency (budget {budget})", "ns"),
        ]),
    ]
    for group, keys, metrics in specs:
        b_idx = index(before["measurements"][group], *keys)
        a_idx = index(after["measurements"][group], *keys)
        for key in sorted(set(b_idx) | set(a_idx), key=str):
            b, a = b_idx.get(key), a_idx.get(key)
            ref = b or a
            labels = {
                "resource": ref.get("resource", ""),
                "cycles": ref.get("cycles", ""),
                "requests": ref.get("requests", ""),
                "deadline": _ms(ref.get("deadline_ns")),
                "budget": _ms(ref.get("budget_ns")),
            }
            for field, label, unit in metrics:
                bv = b.get(field) if b else None
                av = a.get(field) if a else None
                change = None
                if bv not in (None, 0) and av is not None:
                    change = round((av - bv) * 100.0 / bv, 1)
                rows.append({
                    "group": group,
                    "thread": ref["thread"],
                    "priority": ref.get("priority"),
                    "metric": label.format(**labels),
                    "field": field,
                    "unit": unit,
                    "before": bv,
                    "after": av,
                    "change_pct": change,
                    "better": None if bv is None or av is None else av <= bv,
                })
    # The thread with the highest priority waiting on a lock is the one the user cares about.
    return rows


def _finding_rows(before: dict, after: dict) -> list[dict]:
    b_types = {f["type"]: f for f in before["findings"]}
    a_types = {f["type"]: f for f in after["findings"]}
    rows = []
    for t in sorted(set(b_types) | set(a_types)):
        b, a = b_types.get(t), a_types.get(t)
        status = "resolved" if b and not a else "new" if a and not b else "persisting"
        rows.append({
            "type": t,
            "status": status,
            "before": {"id": b["id"], "severity": b["severity"], "title": b["title"]} if b else None,
            "after": {"id": a["id"], "severity": a["severity"], "title": a["title"]} if a else None,
        })
    return rows


NOISE_NS = 100_000  # differences below 0.1 ms are scheduler noise, not a result


def significant(row: dict) -> bool:
    if row["before"] is None or row["after"] is None:
        return True
    if row["unit"] == "ns":
        return max(row["before"], row["after"]) >= NOISE_NS
    return True


def _verdict(findings: list[dict]) -> str:
    statuses = {f["status"] for f in findings}
    if not findings:
        return "clean"  # no problem before or after
    if "new" in statuses:
        return "regressed"
    if statuses == {"resolved"}:
        return "fixed"
    if "resolved" in statuses:
        return "partially fixed"
    return "not fixed"


def _summary(result: dict) -> list[str]:
    lines = []
    for f in result["findings"]:
        if f["status"] == "resolved":
            lines.append(f"{f['type']}: gone after the fix (was {f['before']['severity']}: {f['before']['title']}).")
        elif f["status"] == "persisting":
            lines.append(f"{f['type']}: still present ({f['after']['title']}).")
        else:
            lines.append(f"{f['type']}: NEW after the change ({f['after']['title']}).")
    for row in result["metrics"]:
        if row["before"] is None or row["after"] is None or row["before"] == row["after"]:
            continue
        if not significant(row):
            continue
        if row["field"] in ("max_ns", "worst_response_ns", "worst_latency_ns", "misses", "violations"):
            fmt = _ms if row["unit"] == "ns" else str
            pct = f" ({row['change_pct']:+.0f}%)" if row["change_pct"] is not None else ""
            lines.append(f"{row['thread']} {row['metric']}: {fmt(row['before'])} -> {fmt(row['after'])}{pct}.")
    return lines


def compare_docs(before: dict, after: dict) -> dict:
    result = {
        "before": {"trace_file": before["trace_file"], "findings": len(before["findings"]),
                   "scenario": before["summary"].get("scenario")},
        "after": {"trace_file": after["trace_file"], "findings": len(after["findings"]),
                  "scenario": after["summary"].get("scenario")},
        "findings": _finding_rows(before, after),
        "metrics": _metric_rows(before, after),
        "warnings": [],
    }
    b_sc, a_sc = result["before"]["scenario"], result["after"]["scenario"]
    if b_sc and a_sc and b_sc.get("name") != a_sc.get("name"):
        result["warnings"].append(
            f"traces come from different programs ({b_sc.get('name')} vs {a_sc.get('name')})")
    result["verdict"] = _verdict(result["findings"])
    result["summary"] = _summary(result)
    return result


def compare_traces(before_path: str | Path, after_path: str | Path) -> dict:
    return compare_docs(analyze_with_measurements(before_path), analyze_with_measurements(after_path))
