"""interfaces/web request validation (no server, no QNX target, no Ollama)."""

import unittest

from interfaces.web.server import BadRequest, _program, handle_get, handle_post


class WebValidationTest(unittest.TestCase):
    def test_traces_are_addressed_by_name_only(self):
        for bad in ("../../etc/passwd", "/etc/passwd", "", None):
            with self.assertRaises(BadRequest):
                handle_get("/api/analyze", {"trace": [bad]} if bad is not None else {})

    def test_program_names(self):
        self.assertEqual(_program("priority_inversion_bug"), "priority_inversion_bug")
        for bad in ("../../bin/sh", "a;reboot", ".hidden", "", "a b"):
            with self.assertRaises(BadRequest):
                _program(bad)

    def test_capture_mode_checked(self):
        with self.assertRaises(BadRequest):
            handle_post("/api/capture", {"program": "x", "mode": "forever"})

    def test_empty_question(self):
        with self.assertRaises(BadRequest):
            handle_post("/api/ask", {"trace": "x", "question": "  "})

    def test_unknown_route(self):
        with self.assertRaises(FileNotFoundError):
            handle_get("/api/nope", {})


if __name__ == "__main__":
    unittest.main()
