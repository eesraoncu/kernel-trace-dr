"""Parser for the text that QNX `traceprinter` prints for a .kev file.

Two line layouts are accepted, because traceprinter's output depends on its options:

  classic : t:0x4f82017a CPU:00 PROCESS :PROCCREATE_NAME
  numbered: e:0000000010 t:0.000.016us c:0x004be9a514 CPU:01 SYSTEM :...

A record can continue on indented lines that hold more `key:value` parameters.
Classic timestamps are the low 32 bits of the CPU cycle counter; CONTROL :TIME events
carry the high 32 bits (msb). Cycles are turned into nanoseconds with the header's
TRACE_CYCLES_PER_SEC.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

HEADER_RE = re.compile(r"^\s*(TRACE_[A-Z0-9_]+)::\s*(.*?)\s*$")
EVENT_RE = re.compile(
    r"^(?:e:(?P<e>\d+)\s+)?"
    r"t:(?P<t>\S+)\s+"
    r"(?:c:(?P<c>0x[0-9a-fA-F]+)\s+)?"
    r"CPU:\s*(?P<cpu>\d+)\s+"
    r"(?P<cls>[A-Z][A-Z0-9_]*)\s*:\s*"
    r"(?P<ev>[A-Za-z0-9_]+)?"
    r"(?P<rest>.*)$"
)
KV_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_]*):("(?:[^"\\]|\\.)*"|[^\s,]+)')
DOTTED_TIME_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)us$")
PLAIN_US_RE = re.compile(r"^(\d+(?:\.\d+)?)us$")

DEFAULT_CYCLES_PER_SEC = 1_000_000_000


@dataclass
class Event:
    """One kernel or user event."""

    index: int  # event number (traceprinter's e: when present, else line order)
    ts_ns: int  # nanoseconds since the first event of the trace
    cpu: int
    cls: str  # PROCESS, THREAD, KER_CALL, USREVENT, CONTROL, ...
    name: str  # THRUNNING, PROCCREATE_NAME, ...
    fields: dict[str, str] = field(default_factory=dict)
    raw: str = ""

    def int_field(self, *names: str) -> int | None:
        for name in names:
            value = self.fields.get(name)
            if value is None:
                continue
            try:
                return int(value, 0)
            except ValueError:
                continue
        return None


@dataclass
class TraceData:
    header: dict[str, str]
    events: list[Event]
    source: str = ""

    @property
    def duration_ns(self) -> int:
        return self.events[-1].ts_ns if self.events else 0


def _parse_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for key, value in KV_RE.findall(text):
        if value.startswith('"') and value.endswith('"'):
            value = value[1:-1]
        fields.setdefault(key, value)
    return fields


class _Clock:
    """Rebuilds 64-bit cycle counts from 32-bit timestamps."""

    def __init__(self, cycles_per_sec: int):
        self.cycles_per_sec = cycles_per_sec or DEFAULT_CYCLES_PER_SEC
        self.msb = 0
        self.last_lsb: int | None = None
        self.origin: int | None = None

    def set_msb(self, msb: int) -> None:
        self.msb = msb
        self.last_lsb = None

    def to_ns(self, token: str, cycles_token: str | None) -> int:
        if cycles_token:
            return self._cycles_to_ns(int(cycles_token, 16))
        match = DOTTED_TIME_RE.match(token)
        if match:
            sec, msec, usec = (int(g) for g in match.groups())
            return self._rebase(((sec * 1000 + msec) * 1000 + usec) * 1000)
        match = PLAIN_US_RE.match(token)
        if match:
            return self._rebase(int(float(match.group(1)) * 1000))
        lsb = int(token, 16) & 0xFFFFFFFF
        if self.last_lsb is not None and lsb < self.last_lsb and self.last_lsb - lsb > 0x80000000:
            self.msb += 1  # 32-bit wrap without a CONTROL :TIME event
        self.last_lsb = lsb
        return self._cycles_to_ns((self.msb << 32) | lsb)

    def _cycles_to_ns(self, cycles: int) -> int:
        return self._rebase(cycles * 1_000_000_000 // self.cycles_per_sec)

    def _rebase(self, ns: int) -> int:
        if self.origin is None:
            self.origin = ns
        return ns - self.origin


def parse_text(text: str, source: str = "") -> TraceData:
    header: dict[str, str] = {}
    pending: list[tuple[dict, list[str]]] = []

    for line in text.splitlines():
        if not line.strip():
            continue
        header_match = HEADER_RE.match(line)
        if header_match and not pending:
            header[header_match.group(1)] = header_match.group(2)
            continue
        event_match = EVENT_RE.match(line.strip())
        if event_match:
            pending.append((event_match.groupdict(), [line.strip()]))
        elif pending and line[:1].isspace():
            pending[-1][1].append(line.strip())

    clock = _Clock(_cycles_per_sec(header))
    events: list[Event] = []
    for order, (groups, lines) in enumerate(pending):
        raw = " ".join(lines)
        rest = (groups.get("rest") or "") + " " + " ".join(lines[1:])
        fields = _parse_fields(rest)
        cls = groups["cls"]
        name = groups.get("ev") or ""
        if cls == "CONTROL" and name == "TIME" and "msb" in fields:
            clock.set_msb(int(fields["msb"], 16))
        ts_ns = clock.to_ns(groups["t"], groups.get("c"))
        index = int(groups["e"]) if groups.get("e") else order
        events.append(Event(index, ts_ns, int(groups["cpu"]), cls, name, fields, raw))

    events.sort(key=lambda ev: (ev.ts_ns, ev.index))
    return TraceData(header=header, events=events, source=source)


def parse_file(path: str | Path) -> TraceData:
    path = Path(path)
    return parse_text(path.read_text(encoding="utf-8", errors="replace"), source=path.name)


def _cycles_per_sec(header: dict[str, str]) -> int:
    value = header.get("TRACE_CYCLES_PER_SEC", "")
    try:
        return int(value.split()[0])
    except (ValueError, IndexError):
        return DEFAULT_CYCLES_PER_SEC
