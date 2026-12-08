"""Finding record shared by every detector. Matches docs/findings_schema.json."""

from __future__ import annotations

from dataclasses import dataclass, field

NS_PER_MS = 1_000_000
NS_PER_US = 1_000


@dataclass
class Finding:
    type: str  # priority_inversion | deadline_miss | ipc_chain
    severity: str  # high | medium | low
    title: str
    time_range_ns: tuple[int, int]
    threads: list[dict]
    event_refs: list[int]
    evidence: list[str]
    suggested_fix: str
    metrics: dict = field(default_factory=dict)
    id: str = ""

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "severity": self.severity,
            "title": self.title,
            "time_range_ns": list(self.time_range_ns),
            "threads": self.threads,
            "event_refs": sorted(set(self.event_refs)),
            "evidence": self.evidence,
            "suggested_fix": self.suggested_fix,
            "metrics": self.metrics,
        }


def ms(ns: int) -> str:
    return f"{ns / NS_PER_MS:.2f} ms"


def at(ns: int) -> str:
    return f"t={ns / NS_PER_MS:.2f} ms"
