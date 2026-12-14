"""capture/ tests that do not need a QNX target."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from capture.target import CaptureError, _unique, tracelogger_command


class CaptureHelpersTest(unittest.TestCase):
    def test_self_mode_uses_daemon_tracelogger(self):
        self.assertEqual(tracelogger_command("/tmp/x.kev", "self", None),
                         "tracelogger -d1 -w -n 0 -f /tmp/x.kev")

    def test_duration_mode(self):
        self.assertEqual(tracelogger_command("/tmp/x.kev", "duration", 2.5),
                         "tracelogger -w -n 0 -s 2.5 -f /tmp/x.kev")

    def test_unknown_mode(self):
        with self.assertRaises(CaptureError):
            tracelogger_command("/tmp/x.kev", "forever", None)

    def test_existing_trace_is_never_overwritten(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "a_bug_2026-12-08.kev"
            self.assertEqual(_unique(path), path)
            path.write_bytes(b"x")
            self.assertNotEqual(_unique(path), path)


if __name__ == "__main__":
    unittest.main()
