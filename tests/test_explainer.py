"""explainer/ tests. They use a fake model, so Ollama is not needed."""

import json
import unittest
from pathlib import Path

from detectors.runner import analyze_path
from explainer import ask, explain_findings, validate_claims

FIXTURES = Path(__file__).parent / "fixtures"
PI_BUG = FIXTURES / "priority_inversion_bug.txt"


class FakeClient:
    model = "fake"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts = []

    def chat_json(self, system, user, schema, temperature=0.0):
        self.prompts.append(user)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


def reply(claims, **extra):
    return {"headline": "h", "summary": "s", "claims": claims, "fix": "f", **extra}


class ValidateClaimsTest(unittest.TestCase):
    def test_rejects_uncited_and_foreign_refs(self):
        accepted, rejected = validate_claims(
            [
                {"text": "ok", "event_refs": [1, 2]},
                {"text": "no refs", "event_refs": []},
                {"text": "made up", "event_refs": [1, 999]},
            ],
            allowed_refs={1, 2, 3},
        )
        self.assertEqual([c["text"] for c in accepted], ["ok"])
        self.assertEqual([c["text"] for c in rejected], ["no refs", "made up"])

    def test_flags_numbers_not_in_finding(self):
        accepted, _ = validate_claims(
            [{"text": "waited 35.00 ms, worst 77 ms (#14)", "event_refs": [14]}],
            allowed_refs={14},
            known_numbers={"35"},
        )
        self.assertEqual(accepted[0]["unverified_numbers"], ["77"])


    def test_strips_inline_citations(self):
        accepted, _ = validate_claims(
            [{"text": "high_control waited 35.00 ms (event refs: #17, #29).", "event_refs": [17, 29]},
             {"text": "mid_compute ran [#21] (86%)", "event_refs": [21]}],
            allowed_refs={17, 21, 29},
        )
        self.assertEqual(accepted[0]["text"], "high_control waited 35.00 ms.")
        self.assertEqual(accepted[1]["text"], "mid_compute ran (86%)")

    def test_rejects_invented_durations(self):
        accepted, rejected = validate_claims(
            [
                {"text": "missed 6 times in a 6-second window", "event_refs": [1]},
                {"text": "worst response was 6.00 ms", "event_refs": [1]},
            ],
            allowed_refs={1},
            known_quantities={("6", "ms")},
        )
        self.assertEqual([c["text"] for c in accepted], ["worst response was 6.00 ms"])
        self.assertIn("6 s", rejected[0]["reason"])


class ExplainTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = analyze_path(PI_BUG)
        cls.finding = cls.doc["findings"][0]

    def test_llm_explanation_keeps_only_cited_claims(self):
        refs = self.finding["event_refs"]
        client = FakeClient(reply([
            {"text": "high_control waited 35.00 ms", "event_refs": refs[:2]},
            {"text": "this is uncited", "event_refs": []},
        ]))
        out = explain_findings(self.doc, client, trace_path=PI_BUG)["explanations"][0]
        self.assertEqual(out["source"], "llm")
        self.assertEqual(len(out["claims"]), 1)
        self.assertEqual(len(out["rejected_claims"]), 1)
        # the model saw the real cited events
        self.assertIn(f"#{refs[0]} t=", client.prompts[0])

    def test_falls_back_to_template_when_nothing_is_cited(self):
        client = FakeClient(reply([{"text": "uncited", "event_refs": []}]))
        out = explain_findings(self.doc, client)["explanations"][0]
        self.assertEqual(out["source"], "template")
        self.assertEqual(out["fallback_reason"], "model produced no cited claims")
        self.assertEqual([c["text"] for c in out["claims"]], self.finding["evidence"])

    def test_retries_when_model_switches_script(self):
        refs = self.finding["event_refs"]
        client = FakeClient(
            reply([{"text": "高优先级线程", "event_refs": refs}]),
            reply([{"text": "high_control bekledi", "event_refs": refs}]),
        )
        out = explain_findings(self.doc, client, lang="tr")["explanations"][0]
        self.assertEqual(out["source"], "llm")
        self.assertEqual(out["claims"][0]["text"], "high_control bekledi")

    def test_no_client_gives_template(self):
        out = explain_findings(self.doc, None)["explanations"][0]
        self.assertEqual(out["source"], "template")
        self.assertEqual(out["fix"], self.finding["suggested_fix"])
        json.dumps(out)  # serializable

    def test_ask_validates_claims(self):
        refs = self.finding["event_refs"]
        client = FakeClient({"answer": "priority inversion", "claims": [
            {"text": "cited", "event_refs": [refs[0]]},
            {"text": "invented", "event_refs": [123456]},
        ]})
        out = ask("Why does my control loop jitter?", self.doc, client)
        self.assertEqual([c["text"] for c in out["claims"]], ["cited"])
        self.assertEqual(len(out["rejected_claims"]), 1)


if __name__ == "__main__":
    unittest.main()
