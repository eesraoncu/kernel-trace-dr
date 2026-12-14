"""One API for the CLI, the web UI and the MCP server.

Every function returns plain JSON-serializable dicts.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from capture import QnxTarget, capture_trace, ensure_qnx_env
from detectors.runner import analyze_model
from explainer import ask as _ask
from explainer import default_client, explain_finding
from parser import load_trace
from state_model import build_model
from verify import compare_docs, measure

ensure_qnx_env()  # traceprinter works even when qnxsdp-env.sh was not sourced

REPO = Path(__file__).resolve().parent.parent
TRACES = REPO / "traces"


# ----------------------------------------------------------------------------- loading

class _Loaded:
    """A parsed trace with its findings, kept so explain/ask/timeline do not parse twice."""

    def __init__(self, path: Path):
        self.path = path
        self.trace = load_trace(path)
        self.model = build_model(self.trace)
        self.doc = analyze_model(self.model, path.name)
        self.doc["measurements"] = measure(self.model)
        self.events = {e.index: e for e in self.trace.events}


_CACHE: dict[tuple[str, float], _Loaded] = {}


def resolve_trace(path: str | Path) -> Path:
    """Accept a path, or a bare file name / stem from traces/."""
    p = Path(path)
    if p.is_file():
        return p.resolve()
    # .kev needs the host traceprinter; fall back to the saved .txt when it is not on PATH.
    order = (".kev", ".txt") if shutil.which("traceprinter") else (".txt", ".kev")
    for candidate in (TRACES / p, *(TRACES / f"{p}{ext}" for ext in order)):
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError(f"trace not found: {path}")


def load(path: str | Path) -> _Loaded:
    p = resolve_trace(path)
    key = (str(p), p.stat().st_mtime)
    if key not in _CACHE:
        if len(_CACHE) > 16:
            _CACHE.clear()
        _CACHE[key] = _Loaded(p)
    return _CACHE[key]


def list_traces() -> list[dict]:
    """Traces in traces/ (a .kev and its .txt count once; the .txt is preferred for speed)."""
    items: dict[str, dict] = {}
    for f in sorted(TRACES.glob("*")):
        if f.suffix not in (".kev", ".txt"):
            continue
        entry = items.setdefault(f.stem, {"name": f.stem, "kev": None, "txt": None})
        entry[f.suffix[1:]] = f.name
    return list(items.values())


# ----------------------------------------------------------------------------- operations

def target_status() -> dict:
    return QnxTarget().status()


def capture(program: str, args: list[str] | None = None, mode: str = "self", seconds: float = 1.0,
            binary: str | None = None, name: str | None = None) -> dict:
    return capture_trace(program, args=args, mode=mode, seconds=seconds, binary=binary, name=name)


def analyze(path: str | Path) -> dict:
    return load(path).doc


def explain(path: str | Path, finding_id: str | None = None, lang: str = "en",
            use_llm: bool = True, model: str | None = None) -> dict:
    loaded = load(path)
    client = default_client(model) if use_llm else None
    findings = [f for f in loaded.doc["findings"] if finding_id is None or f["id"] == finding_id]
    return {
        "trace_file": loaded.doc["trace_file"],
        "lang": lang,
        "llm": getattr(client, "model", None),
        "explanations": [explain_finding(f, client, loaded.events, lang) for f in findings],
    }


def ask(path: str | Path, question: str, lang: str = "en", model: str | None = None) -> dict:
    loaded = load(path)
    client = default_client(model)
    if client is None:
        return {"question": question, "answer": "The local model (Ollama) is not running.",
                "claims": [], "rejected_claims": [], "model": None}
    result = _ask(question, loaded.doc, client, lang=lang)
    return result


def compare(before: str | Path, after: str | Path) -> dict:
    return compare_docs(load(before).doc, load(after).doc)


def timeline(path: str | Path, max_threads: int = 12) -> dict:
    """Thread state intervals for the web timeline, limited to the interesting threads."""
    loaded = load(path)
    doc, model = loaded.doc, loaded.model
    involved = {(t["pid"], t["tid"]) for f in doc["findings"] for t in f["threads"]}
    named = {m.thread_key for m in model.markers_of("thread") if m.thread_key}
    keys = [k for k in model.threads if k in involved or k in named]
    if not keys:  # no markers: busiest threads
        keys = sorted(model.threads, key=lambda k: -len(model.threads[k].intervals))[:max_threads]
    keys = sorted(keys, key=lambda k: -(model.threads[k].priority or 0))[:max_threads]

    starts = [m.ts_ns for m in model.markers if m.kind in ("thread", "scenario")]
    t0 = min(starts) if starts else 0
    threads = []
    for key in keys:
        th = model.threads[key]
        threads.append({
            "pid": th.pid, "tid": th.tid, "name": th.label, "priority": th.priority,
            "intervals": [[iv.start_ns, iv.end_ns, iv.state] for iv in th.intervals if iv.end_ns >= t0],
        })
    markers = [{"t": m.ts_ns, "kind": m.kind, "tid": m.tid, "attrs": m.attrs, "event": m.event_index}
               for m in model.markers if m.kind not in ("thread", "scenario")]
    return {
        "trace_file": doc["trace_file"],
        "start_ns": t0,
        "end_ns": loaded.trace.duration_ns,
        "threads": threads,
        "markers": markers,
        "findings": [{"id": f["id"], "type": f["type"], "severity": f["severity"], "title": f["title"],
                      "time_range_ns": f["time_range_ns"]} for f in doc["findings"]],
    }


def events(path: str | Path, ids: list[int]) -> list[dict]:
    """Time and a short description of the given event numbers (for citations in the UI)."""
    loaded = load(path)
    names = {k: t.label for k, t in loaded.model.threads.items()}
    out = []
    for i in ids[:200]:
        e = loaded.events.get(i)
        if e is None:
            continue
        key = (e.int_field("pid"), e.int_field("tid"))
        marker = next((m for m in loaded.model.markers if m.event_index == i), None)
        if marker and marker.thread_key:
            key = marker.thread_key
        text = e.fields.get("str") or e.fields.get("STR") or " ".join(
            f"{k}:{v}" for k, v in e.fields.items() if not k.startswith("d") or k == "data")
        out.append({"index": i, "ts_ns": e.ts_ns, "class": e.cls, "name": e.name,
                    "thread": names.get(key), "text": text[:160]})
    return out


def dumps(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)
