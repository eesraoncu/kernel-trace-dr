"""Extracts the KTD|... user-event markers that the Bug Zoo programs emit.

Marker text: KTD|<kind>|key=value|key=value|...|pid=<pid>|tid=<tid>
They are found by scanning each event's raw text, so the exact layout traceprinter uses
for user string events does not matter.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .traceprinter import Event, TraceData

MARKER_RE = re.compile(r"KTD\|[^\s\"]+")


@dataclass
class Marker:
    kind: str
    ts_ns: int
    event_index: int
    pid: int | None
    tid: int | None
    attrs: dict[str, str] = field(default_factory=dict)

    @property
    def thread_key(self) -> tuple[int, int] | None:
        if self.pid is None or self.tid is None:
            return None
        return (self.pid, self.tid)

    def int_attr(self, name: str, default: int | None = None) -> int | None:
        try:
            return int(self.attrs[name])
        except (KeyError, ValueError):
            return default


def parse_marker(text: str, event: Event) -> Marker | None:
    parts = text.split("|")
    if len(parts) < 2 or parts[0] != "KTD":
        return None
    attrs: dict[str, str] = {}
    for part in parts[2:]:
        if "=" in part:
            key, value = part.split("=", 1)
            attrs[key] = value
    pid = _to_int(attrs.pop("pid", None))
    tid = _to_int(attrs.pop("tid", None))
    return Marker(parts[1], event.ts_ns, event.index, pid, tid, attrs)


DWORD_RE = re.compile(r"\bd(\d+):0x([0-9a-fA-F]+)")


def decode_dwords(raw: str) -> str:
    """Rebuild a user event string from its d0..dN words.

    traceprinter sometimes prints a USREVENT without its STR:"..." text, only the raw
    32-bit words (little-endian), e.g. d0:0x7c44544b = "KTD|". Seen on real QNX 8.0 traces.
    """
    words = sorted((int(i), int(v, 16)) for i, v in DWORD_RE.findall(raw))
    data = b"".join(v.to_bytes(4, "little") for _, v in words)
    return data.split(b"\0", 1)[0].decode("utf-8", "replace")


def extract_markers(trace: TraceData) -> list[Marker]:
    markers: list[Marker] = []
    for event in trace.events:
        texts = MARKER_RE.findall(event.raw)
        if not texts and event.cls == "USREVENT" and "d0:0x" in event.raw:
            texts = MARKER_RE.findall(decode_dwords(event.raw))
        for text in texts:
            marker = parse_marker(text, event)
            if marker:
                markers.append(marker)
    return markers


def _to_int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None
