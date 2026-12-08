"""Runs every detector and produces the findings JSON shared with explainer/ and interfaces/."""

from __future__ import annotations

from pathlib import Path

from parser import load_trace
from state_model import SystemModel, build_model

from . import deadline_miss, ipc_chain, priority_inversion

DETECTORS = {
    "priority_inversion": priority_inversion.detect,
    "deadline_miss": deadline_miss.detect,
    "ipc_chain": ipc_chain.detect,
}

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def analyze_model(model: SystemModel, trace_name: str = "") -> dict:
    findings = []
    for detect in DETECTORS.values():
        findings.extend(detect(model))
    findings.sort(key=lambda f: (SEVERITY_ORDER.get(f.severity, 9), f.time_range_ns[0]))
    for number, finding in enumerate(findings, start=1):
        finding.id = f"F{number}"

    scenario = next(iter(model.markers_of("scenario")), None)
    return {
        "trace_file": trace_name or model.trace.source,
        "summary": {
            "events": len(model.trace.events),
            "duration_ns": model.trace.duration_ns,
            "threads": len(model.threads),
            "markers": len(model.markers),
            "kernel_thread_states": model.has_kernel_states,
            "scenario": dict(scenario.attrs) if scenario else None,
        },
        "findings": [f.as_dict() for f in findings],
    }


def analyze_path(path: str | Path) -> dict:
    trace = load_trace(path)
    return analyze_model(build_model(trace), Path(path).name)
