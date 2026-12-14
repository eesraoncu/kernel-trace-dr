"""MCP server protocol tests (no QNX target, no Ollama)."""

import io
import json
import unittest

from interfaces.mcp.server import SUPPORTED_VERSIONS, handle, serve


def rpc(method, params=None, msg_id=1):
    msg = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        msg["params"] = params
    return handle(msg)


def call(name, **arguments):
    return rpc("tools/call", {"name": name, "arguments": arguments})["result"]


class ProtocolTest(unittest.TestCase):
    def test_initialize_negotiates_version(self):
        r = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})
        self.assertEqual(r["result"]["protocolVersion"], "2025-06-18")
        self.assertIn("tools", r["result"]["capabilities"])
        r = rpc("initialize", {"protocolVersion": "1999-01-01"})
        self.assertEqual(r["result"]["protocolVersion"], SUPPORTED_VERSIONS[0])

    def test_notifications_get_no_response(self):
        self.assertIsNone(handle({"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_tools_list_has_the_four_required_tools(self):
        names = {t["name"] for t in rpc("tools/list")["result"]["tools"]}
        self.assertLessEqual({"capture_trace", "analyze_trace", "explain_finding", "compare_traces"}, names)
        for tool in rpc("tools/list")["result"]["tools"]:
            self.assertEqual(tool["inputSchema"]["type"], "object")

    def test_unknown_method_and_tool(self):
        self.assertEqual(rpc("nope")["error"]["code"], -32601)
        self.assertEqual(rpc("tools/call", {"name": "nope"})["error"]["code"], -32602)

    def test_serve_parse_error(self):
        out = io.StringIO()
        serve(io.StringIO("not json\n"), out)
        self.assertEqual(json.loads(out.getvalue())["error"]["code"], -32700)


class ToolTest(unittest.TestCase):
    FIXTURE = "tests/fixtures/priority_inversion_bug.txt"

    def test_analyze_fixture(self):
        r = call("analyze_trace", trace=self.FIXTURE)
        self.assertFalse(r["isError"])
        self.assertEqual(r["structuredContent"]["findings"][0]["type"], "priority_inversion")
        self.assertIn("[F1] HIGH priority_inversion", r["content"][0]["text"])

    def test_explain_without_llm(self):
        r = call("explain_finding", trace=self.FIXTURE, use_llm=False)
        self.assertFalse(r["isError"])
        self.assertEqual(r["structuredContent"]["explanations"][0]["source"], "template")

    def test_compare_fixtures(self):
        r = call("compare_traces", before=self.FIXTURE, after="tests/fixtures/priority_inversion_fixed.txt")
        self.assertEqual(r["structuredContent"]["verdict"], "fixed")

    def test_arbitrary_files_are_refused(self):
        for bad in ("/etc/passwd", "../../etc/passwd", "README.md", "no_such_trace"):
            r = call("analyze_trace", trace=bad)
            self.assertTrue(r["isError"], bad)

    def test_capture_rejects_shell_tricks(self):
        r = call("capture_trace", program="x; reboot")
        self.assertTrue(r["isError"])


if __name__ == "__main__":
    unittest.main()
