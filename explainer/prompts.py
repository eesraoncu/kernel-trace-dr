"""Prompts and output schemas for the explainer."""

from __future__ import annotations

import json

CLAIMS_SCHEMA = {
    "type": "object",
    "required": ["headline", "summary", "claims", "fix"],
    "properties": {
        "headline": {"type": "string"},
        "summary": {"type": "string"},
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["text", "event_refs"],
                "properties": {
                    "text": {"type": "string"},
                    "event_refs": {"type": "array", "items": {"type": "integer"}},
                },
            },
        },
        "fix": {"type": "string"},
    },
}

def with_allowed_refs(schema: dict, allowed: list[int]) -> dict:
    """Copy of schema whose event_refs may only hold the allowed numbers.

    Ollama turns the schema into a grammar, so the model cannot write an event number that is
    not in the finding. validate_claims() still checks the reply.
    """
    import copy

    out = copy.deepcopy(schema)
    claim = out["properties"]["claims"]["items"]
    claim["properties"]["event_refs"] = {
        "type": "array",
        "minItems": 1,
        "items": {"type": "integer", "enum": sorted(set(allowed))},
    }
    return out


ANSWER_SCHEMA = {
    "type": "object",
    "required": ["answer", "claims"],
    "properties": {
        "answer": {"type": "string"},
        "claims": CLAIMS_SCHEMA["properties"]["claims"],
    },
}

TYPE_BACKGROUND = {
    "priority_inversion": (
        "Priority inversion: a high-priority thread waits for a resource held by a low-priority thread, "
        "and a medium-priority thread that does not need the resource preempts the holder, so the "
        "high-priority thread waits for unrelated work."
    ),
    "deadline_miss": (
        "Deadline miss: a periodic thread did not finish its work before its period or deadline ended."
    ),
    "ipc_chain": (
        "IPC chain: in QNX message passing, MsgSend blocks the client (SEND/REPLY blocked) until the "
        "server replies. When servers call other servers, the waits add up into a blocking chain."
    ),
}

SYSTEM = """You explain real-time bugs found in QNX kernel traces to embedded developers.

Rules:
- Use ONLY the facts given in FINDING and EVENTS. Never invent threads, numbers or causes.
- Every claim must list in event_refs the event numbers (#N) that support it.
- Event numbers are identifiers, not times. Times are written as t=... ms.
- Only use event numbers that appear in ALLOWED_EVENT_REFS.
- Copy durations and percentages exactly as written in the evidence, with their units.
  Do not compute new totals, rates or time windows.
- Plain language, short sentences, no marketing words. {lang_rule}
- headline: one sentence. summary: 2-3 sentences. claims: 2-5 items. fix: 1-2 sentences, concrete."""

LANG_RULES = {
    "en": "Write in English.",
    "tr": ("Write every text field in Turkish (Türkçe, Latin alphabet). Never use Chinese or any "
           "other language. Keep thread names, API names and numbers unchanged."),
}


def system_prompt(lang: str = "en") -> str:
    return SYSTEM.format(lang_rule=LANG_RULES.get(lang, LANG_RULES["en"]))


def finding_prompt(finding: dict, event_lines: list[str], lang: str = "en") -> str:
    facts = {
        "type": finding["type"],
        "severity": finding["severity"],
        "title": finding.get("title", ""),
        "time_range_ms": [round(t / 1e6, 3) for t in finding["time_range_ns"]],
        "threads": finding["threads"],
        "evidence": finding["evidence"],
        "metrics": finding.get("metrics", {}),
        "suggested_fix": finding["suggested_fix"],
    }
    parts = [
        "BACKGROUND: " + TYPE_BACKGROUND.get(finding["type"], ""),
        "FINDING:\n" + json.dumps(facts, indent=2, ensure_ascii=False),
        "ALLOWED_EVENT_REFS: " + ", ".join(str(r) for r in finding["event_refs"]),
    ]
    if event_lines:
        parts.append("EVENTS:\n" + "\n".join(event_lines))
    parts.append("Explain this finding." + LANG_REMINDER.get(lang, ""))
    return "\n\n".join(parts)


LANG_REMINDER = {"tr": " Answer in Turkish (Türkçe)."}


def question_prompt(question: str, findings: list[dict], event_lines: list[str], lang: str = "en") -> str:
    compact = [
        {
            "id": f["id"],
            "type": f["type"],
            "severity": f["severity"],
            "title": f.get("title", ""),
            "evidence": f["evidence"],
            "event_refs": f["event_refs"],
            "suggested_fix": f["suggested_fix"],
        }
        for f in findings
    ]
    allowed = sorted({r for f in findings for r in f["event_refs"]})
    parts = [
        "FINDINGS:\n" + json.dumps(compact, indent=2, ensure_ascii=False),
        "ALLOWED_EVENT_REFS: " + ", ".join(str(r) for r in allowed),
    ]
    if event_lines:
        parts.append("EVENTS:\n" + "\n".join(event_lines))
    parts.append(
        "QUESTION: " + question + "\n"
        "Answer using only the findings. Developers describe threads by their role: map the "
        "question to the threads whose names match it (for example 'control loop' -> a thread named "
        "*control*). Start 'answer' with the direct cause, then the fix. Only if no finding involves "
        "the threads or symptom asked about, say so and return no claims."
        + LANG_REMINDER.get(lang, "")
    )
    return "\n\n".join(parts)
