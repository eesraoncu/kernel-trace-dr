import json
import unittest

from detectors import analyze_model
from parser import parse_text
from state_model import build_model
from tests.synth import SCENARIOS

REQUIRED_KEYS = {
    "id", "type", "severity", "title", "time_range_ns", "threads",
    "event_refs", "evidence", "suggested_fix", "metrics",
}


def analyze(text: str) -> dict:
    return analyze_model(build_model(parse_text(text)), "test")


def without_kernel_states(text: str) -> str:
    """Keeps only markers, as if the trace had no THREAD-class events."""
    return "\n".join(line for line in text.splitlines() if "THREAD  :" not in line) + "\n"


class DetectorTests(unittest.TestCase):
    def test_each_bug_is_found_and_each_fix_is_clean(self):
        for name, build in SCENARIOS.items():
            with self.subTest(scenario=name):
                bug = analyze(build(False))
                types = [f["type"] for f in bug["findings"]]
                self.assertEqual(types, [name], f"bug variant of {name}")
                fixed = analyze(build(True))
                self.assertEqual(fixed["findings"], [], f"fixed variant of {name}")

    def test_findings_follow_the_shared_schema(self):
        for name, build in SCENARIOS.items():
            with self.subTest(scenario=name):
                result = analyze(build(False))
                json.dumps(result)  # serialisable
                for finding in result["findings"]:
                    self.assertTrue(REQUIRED_KEYS <= finding.keys())
                    self.assertIn(finding["severity"], {"high", "medium", "low"})
                    self.assertTrue(finding["event_refs"], "every finding cites events")
                    start, end = finding["time_range_ns"]
                    self.assertLessEqual(start, end)
                    for thread in finding["threads"]:
                        self.assertTrue({"pid", "tid", "name", "priority"} <= thread.keys())

    def test_priority_inversion_details(self):
        finding = analyze(SCENARIOS["priority_inversion"](False))["findings"][0]
        names = [t["name"] for t in finding["threads"]]
        self.assertEqual(names, ["high_control", "low_logger", "mid_compute"])
        self.assertEqual(finding["metrics"]["occurrences"], 5)
        self.assertGreater(finding["metrics"]["worst_wait_ns"], 30_000_000)

    def test_deadline_miss_names_the_interferer(self):
        finding = analyze(SCENARIOS["deadline_miss"](False))["findings"][0]
        self.assertEqual(finding["threads"][1]["name"], "telemetry_logger")
        self.assertGreaterEqual(finding["metrics"]["misses"], 3)

    def test_ipc_chain_bottleneck_is_server_b(self):
        finding = analyze(SCENARIOS["ipc_chain"](False))["findings"][0]
        self.assertEqual(finding["metrics"]["chain"], ["A", "B"])
        segments = finding["metrics"]["segments_ns"]
        worst = max(segments, key=segments.get)
        self.assertIn("server B", worst)

    def test_markers_alone_still_find_the_bugs(self):
        for name, build in SCENARIOS.items():
            with self.subTest(scenario=name):
                result = analyze(without_kernel_states(build(False)))
                self.assertFalse(result["summary"]["kernel_thread_states"])
                self.assertEqual([f["type"] for f in result["findings"]], [name])


if __name__ == "__main__":
    unittest.main()
