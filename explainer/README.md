# explainer

Turns `detectors/` findings into plain-language explanations with a **local LLM** (Ollama).
No API cost, and trace data never leaves the developer's machine.

```bash
python -m detectors traces/priority_inversion_bug.kev --out findings.json
python -m explainer findings.json --trace traces/priority_inversion_bug.kev
python -m explainer findings.json --ask "Why does my control loop jitter?"
python -m explainer findings.json --no-llm          # deterministic, no model needed
```

Options: `--model` (default `qwen2.5:7b`, or `KTD_MODEL`), `--lang en|tr`, `--finding F1`,
`--json`, `--out`. `OLLAMA_HOST` overrides `http://localhost:11434`.

## No claim without evidence

The model is never trusted on its own. Each explanation goes through four guards:

1. **Facts only from the detector.** The prompt holds the finding (evidence, metrics, threads)
   and, with `--trace`, the raw lines of the cited events (`#17 t=11.010 ms ... (high_control)`).
2. **Constrained citations.** The JSON schema sent to Ollama limits `event_refs` to the
   finding's own event numbers (`enum`), so the model cannot cite an event that does not exist.
3. **Validation in code** (`validate_claims`). A claim is rejected if it has no citation, cites
   an event outside the finding, or states a duration or percentage the detector did not
   measure (e.g. "a 6-second window"). Rejected claims are returned in `rejected_claims` with
   the reason, never shown as fact.
4. **Fallback.** If Ollama is down, or the model produces no valid claim after a retry, the
   explanation is built from the detector's evidence (`"source": "template"`).

## Output

```json
{
  "trace_file": "priority_inversion_bug.kev",
  "lang": "en",
  "explanations": [{
    "finding_id": "F1", "type": "priority_inversion", "severity": "high",
    "time_range_ns": [11010000, 46010000],
    "headline": "...", "summary": "...",
    "claims": [{"text": "high_control waited 35.00 ms for 'A' ...", "event_refs": [17, 29]}],
    "fix": "...",
    "rejected_claims": [],
    "source": "llm", "model": "qwen2.5:7b"
  }]
}
```

`--ask` returns `{question, answer, claims, rejected_claims, model}` with the same rules.

## Python API

```python
from explainer import explain_findings, ask, default_client
client = default_client()               # None if Ollama is not running
result = explain_findings(findings_doc, client, trace_path="x.kev")
answer = ask("Why does my control loop jitter?", findings_doc, client)
```

## Model choice

`qwen2.5:7b` (4.7 GB, Q4) on Ubuntu 22.04, 32 GB RAM: about 15 s per finding on CPU,
follows the JSON schema reliably. English output is good. Turkish works but the wording is
weaker; demos use English. Qwen sometimes switches to Chinese; replies in a non-Latin script
are retried automatically.

## Tests

`tests/test_explainer.py` uses a fake model, so it runs without Ollama:
`python -m unittest tests.test_explainer`
