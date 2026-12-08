"""Turns detector findings into plain-language explanations.

Every claim must cite event numbers from the finding's event_refs. Claims without a valid
citation are rejected and reported, never shown as fact.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Protocol

from . import prompts
from .ollama_client import OllamaClient, OllamaError

NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
QUANTITY_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*-?\s*(ms|milliseconds?|us|µs|microseconds?|ns|nanoseconds?|s|secs?|seconds?|%|percent)(?![a-z])",
    re.I,
)
UNIT = {"ms": "ms", "millisecond": "ms", "us": "us", "µs": "us", "microsecond": "us",
        "ns": "ns", "nanosecond": "ns", "s": "s", "sec": "s", "second": "s",
        "%": "%", "percent": "%"}
# "(event refs: #14, #17)" or "[#14]" inside a claim: the citation is already in event_refs.
INLINE_REFS_RE = re.compile(
    r"\s*[\(\[]\s*(?:(?:event\s*refs?|events?|refs?)\s*:?\s*#?|#)\d+(?:\s*(?:,|and)\s*#?\d+)*\s*[\)\]]",
    re.I,
)
FOREIGN_SCRIPT_RE = re.compile(r"[\u0400-\u04ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def wrong_script(reply: dict) -> bool:
    """True if the model drifted into another script (Qwen sometimes answers in Chinese)."""
    texts = [str(v) for k, v in reply.items() if isinstance(v, str)]
    texts += [str(c.get("text", "")) for c in reply.get("claims", []) if isinstance(c, dict)]
    return any(FOREIGN_SCRIPT_RE.search(t) for t in texts)


class ChatClient(Protocol):
    model: str

    def chat_json(self, system: str, user: str, schema: dict, temperature: float = 0.0) -> dict: ...


# --------------------------------------------------------------------------- event context

def load_events(trace_path: str | Path | None) -> dict[int, object]:
    """Index -> parser Event. Empty if no trace is given or it cannot be read."""
    if not trace_path:
        return {}
    from parser import load_trace  # local import: explainer works without a trace

    trace = load_trace(trace_path)
    return {e.index: e for e in trace.events}


def event_lines(refs: list[int], events: dict[int, object], threads: list[dict]) -> list[str]:
    names = {(t["pid"], t["tid"]): t["name"] for t in threads}
    lines = []
    for ref in refs:
        event = events.get(ref)
        if event is None:
            continue
        pid, tid = event.int_field("pid"), event.int_field("tid")
        who = names.get((pid, tid))
        fields = " ".join(f"{k}:{v}" for k, v in event.fields.items())
        line = f"#{ref} t={event.ts_ns / 1e6:.3f} ms {event.cls} {event.name} {fields}".rstrip()
        if who:
            line += f"  ({who})"
        lines.append(line)
    return lines


# --------------------------------------------------------------------------- validation

def _known_numbers(finding: dict) -> set[str]:
    text = " ".join([finding.get("title", ""), *finding["evidence"], str(finding.get("metrics", {}))])
    text += " " + " ".join(str(t["priority"]) for t in finding["threads"])
    text += " " + " ".join(f"{t / 1e6:.2f}" for t in finding["time_range_ns"])
    return {_norm(n) for n in NUMBER_RE.findall(text)}


def _quantities(text: str) -> set[tuple[str, str]]:
    out = set()
    for number, unit in QUANTITY_RE.findall(text):
        unit = unit.lower()
        unit = UNIT.get(unit, UNIT.get(unit.rstrip("s"), unit))
        out.add((_norm(number), unit))
    return out


def _known_quantities(finding: dict) -> set[tuple[str, str]]:
    text = " ".join([finding.get("title", ""), *finding["evidence"]])
    known = _quantities(text)
    for key, value in finding.get("metrics", {}).items():
        if key.endswith("_ns") and isinstance(value, (int, float)):
            known.add((_norm(f"{value / 1e6:.2f}"), "ms"))
    for t in finding["time_range_ns"]:
        known.add((_norm(f"{t / 1e6:.2f}"), "ms"))
    span = finding["time_range_ns"][1] - finding["time_range_ns"][0]
    known.add((_norm(f"{span / 1e6:.2f}"), "ms"))
    return known


def _norm(number: str) -> str:
    return number.rstrip("0").rstrip(".") if "." in number else number


def validate_claims(claims: list[dict], allowed_refs: set[int], known_numbers: set[str] | None = None,
                    known_quantities: set[tuple[str, str]] | None = None):
    """Split claims into accepted and rejected.

    A claim is rejected if it cites no event, cites an event outside allowed_refs, or states a
    duration / percentage that the detector did not measure. Other numbers that do not appear in
    the finding are flagged (kept, but marked unverified).
    """
    accepted, rejected = [], []
    for claim in claims:
        text = INLINE_REFS_RE.sub("", str(claim.get("text", ""))).strip()
        refs = [r for r in claim.get("event_refs", []) if isinstance(r, int)]
        if not text:
            continue
        if not refs:
            rejected.append({"text": text, "event_refs": refs, "reason": "no event citation"})
            continue
        bad = [r for r in refs if r not in allowed_refs]
        if bad:
            rejected.append({"text": text, "event_refs": refs,
                             "reason": f"cites events not in the finding: {bad}"})
            continue
        if known_quantities is not None:
            invented = sorted(q for q in _quantities(text) if q not in known_quantities)
            if invented:
                rejected.append({"text": text, "event_refs": refs,
                                 "reason": "quantity not in the trace evidence: "
                                           + ", ".join(f"{n} {u}" for n, u in invented)})
                continue
        item = {"text": text, "event_refs": sorted(set(refs))}
        if known_numbers is not None:
            unknown = [n for n in NUMBER_RE.findall(_strip_refs(text, refs))
                       if _norm(n) not in known_numbers and len(n) > 1]
            if unknown:
                item["unverified_numbers"] = unknown
        accepted.append(item)
    return accepted, rejected


def _strip_refs(text: str, refs: list[int]) -> str:
    # "#14" or "event 14" are citations, not measurements
    for ref in refs:
        text = re.sub(rf"(#|event\s*){ref}\b", " ", text, flags=re.I)
    return text


# --------------------------------------------------------------------------- template fallback

def template_explanation(finding: dict) -> dict:
    """Deterministic explanation built from the detector's own evidence (no LLM)."""
    refs = finding["event_refs"]
    claims = [{"text": line, "event_refs": refs} for line in finding["evidence"]]
    return {
        "headline": finding.get("title") or finding["type"].replace("_", " "),
        "summary": prompts.TYPE_BACKGROUND.get(finding["type"], ""),
        "claims": claims,
        "fix": finding["suggested_fix"],
    }


# --------------------------------------------------------------------------- public API

def explain_finding(finding: dict, client: ChatClient | None, events: dict | None = None,
                    lang: str = "en", retries: int = 1) -> dict:
    events = events or {}
    allowed = set(finding["event_refs"])
    known = _known_numbers(finding)
    known_q = _known_quantities(finding)
    lines = event_lines(finding["event_refs"], events, finding["threads"])

    result = None
    source = "template"
    error = None
    if client is not None:
        user = prompts.finding_prompt(finding, lines, lang)
        for _ in range(retries + 1):
            try:
                reply = client.chat_json(prompts.system_prompt(lang), user,
                                         prompts.with_allowed_refs(prompts.CLAIMS_SCHEMA, sorted(allowed)))
            except OllamaError as exc:
                error = str(exc)
                break
            if wrong_script(reply):
                error = "model answered in the wrong language"
                continue
            accepted, rejected = validate_claims(reply.get("claims", []), allowed, known, known_q)
            if accepted:
                result = {**reply, "claims": accepted, "rejected_claims": rejected}
                source = "llm"
                break
            error = "model produced no cited claims"
    if result is None:
        result = {**template_explanation(finding), "rejected_claims": []}

    out = {
        "finding_id": finding["id"],
        "type": finding["type"],
        "severity": finding["severity"],
        "time_range_ns": finding["time_range_ns"],
        "headline": result["headline"],
        "summary": result["summary"],
        "claims": result["claims"],
        "fix": result["fix"],
        "rejected_claims": result.get("rejected_claims", []),
        "source": source,
        "model": getattr(client, "model", None) if source == "llm" else None,
    }
    if error and source == "template":
        out["fallback_reason"] = error
    return out


def explain_findings(findings_doc: dict, client: ChatClient | None, trace_path=None,
                     lang: str = "en", only: str | None = None) -> dict:
    events = load_events(trace_path) if trace_path else {}
    selected = [f for f in findings_doc["findings"] if only is None or f["id"] == only]
    return {
        "trace_file": findings_doc["trace_file"],
        "lang": lang,
        "explanations": [explain_finding(f, client, events, lang) for f in selected],
    }


def ask(question: str, findings_doc: dict, client: ChatClient, trace_path=None, lang: str = "en") -> dict:
    """Answer a free question ("Why does my control loop jitter?") from the findings only."""
    findings = findings_doc["findings"]
    if not findings:
        return {"question": question, "answer": "The analysis found no problems in this trace.",
                "claims": [], "rejected_claims": []}
    events = load_events(trace_path) if trace_path else {}
    threads = [t for f in findings for t in f["threads"]]
    refs = sorted({r for f in findings for r in f["event_refs"]})
    lines = event_lines(refs, events, threads)
    user = prompts.question_prompt(question, findings, lines, lang)
    for _ in range(2):
        reply = client.chat_json(prompts.system_prompt(lang), user,
                                 prompts.with_allowed_refs(prompts.ANSWER_SCHEMA, refs))
        if not wrong_script(reply):
            break
    known = set().union(*(_known_numbers(f) for f in findings))
    known_q = set().union(*(_known_quantities(f) for f in findings))
    accepted, rejected = validate_claims(reply.get("claims", []), set(refs), known, known_q)
    return {"question": question, "answer": reply.get("answer", ""), "claims": accepted,
            "rejected_claims": rejected, "model": client.model}


def default_client(model: str | None = None) -> OllamaClient | None:
    client = OllamaClient(model) if model else OllamaClient()
    return client if client.available() else None
