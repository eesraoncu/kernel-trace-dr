"""verify/ tests on the synthetic fixtures (bug vs fixed)."""

import unittest
from pathlib import Path

from verify import compare_traces

FIXTURES = Path(__file__).parent / "fixtures"


def pair(name):
    return compare_traces(FIXTURES / f"{name}_bug.txt", FIXTURES / f"{name}_fixed.txt")


def metric(result, thread, field):
    return next(r for r in result["metrics"] if r["thread"] == thread and r["field"] == field)


class CompareTest(unittest.TestCase):
    def test_priority_inversion_fixed(self):
        r = pair("priority_inversion")
        self.assertEqual(r["verdict"], "fixed")
        self.assertEqual(r["findings"][0]["status"], "resolved")
        wait = metric(r, "high_control", "max_ns")
        self.assertGreater(wait["before"], 30_000_000)
        self.assertLess(wait["after"], 10_000_000)
        self.assertTrue(wait["better"])

    def test_deadline_miss_fixed(self):
        r = pair("deadline_miss")
        self.assertEqual(r["verdict"], "fixed")
        misses = metric(r, "control_loop", "misses")
        self.assertGreater(misses["before"], 0)
        self.assertEqual(misses["after"], 0)

    def test_ipc_chain_fixed(self):
        r = pair("ipc_chain")
        self.assertEqual(r["verdict"], "fixed")
        lat = metric(r, "client_ui", "worst_latency_ns")
        self.assertLess(lat["after"], lat["before"])

    def test_reversed_pair_is_a_regression(self):
        r = compare_traces(FIXTURES / "ipc_chain_fixed.txt", FIXTURES / "ipc_chain_bug.txt")
        self.assertEqual(r["verdict"], "regressed")
        self.assertEqual(r["findings"][0]["status"], "new")

    def test_different_programs_warn(self):
        r = compare_traces(FIXTURES / "ipc_chain_bug.txt", FIXTURES / "deadline_miss_fixed.txt")
        self.assertTrue(r["warnings"])


if __name__ == "__main__":
    unittest.main()
