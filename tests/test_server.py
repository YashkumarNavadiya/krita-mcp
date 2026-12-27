import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from krita_mcp.server import (
    TOOLS,
    handle_rpc_request,
    krita_create_kra,
    krita_export,
)


class TestKritaMCP(unittest.TestCase):
    def test_initialize_and_13_compact_tools_listed(self):
        init_res = handle_rpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_res["result"]["serverInfo"]["name"], "krita-mcp")
        self.assertEqual(init_res["result"]["serverInfo"]["version"], "0.4.0")

        tools_res = handle_rpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in tools_res["result"]["tools"]]
        self.assertEqual(len(TOOLS), 13)
        for expected in (
            "krita_status",
            "krita_file",
            "krita_preview",
            "krita_layer",
            "krita_import",
            "krita_draw",
            "krita_brush",
            "krita_selection",
            "krita_transform",
            "krita_filter",
            "krita_animation",
            "krita_action",
            "krita_batch",
        ):
            self.assertIn(expected, names)

    def test_grouped_tool_and_prompts_dispatch(self):
        prompts_res = handle_rpc_request({"jsonrpc": "2.0", "id": 3, "method": "prompts/list"})
        self.assertGreaterEqual(len(prompts_res["result"]["prompts"]), 2)
        pname = prompts_res["result"]["prompts"][0]["name"]
        pg_res = handle_rpc_request({"jsonrpc": "2.0", "id": 30, "method": "prompts/get", "params": {"name": pname}})
        self.assertIn("messages", pg_res["result"])
        rl_res = handle_rpc_request({"jsonrpc": "2.0", "id": 31, "method": "resources/list"})
        self.assertEqual(rl_res["result"]["resources"][0]["uri"], "krita://capabilities")
        rr_res = handle_rpc_request({"jsonrpc": "2.0", "id": 32, "method": "resources/read", "params": {"uri": "krita://capabilities"}})
        self.assertIn("krita_layer", rr_res["result"]["contents"][0]["text"])

        with patch("krita_mcp.server.requests.post") as mock_post:
            mock_post.return_value.json.return_value = {"status": "added", "name": "Ink"}
            res = handle_rpc_request({
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "krita_layer", "arguments": {"action": "add", "params": {"name": "Ink"}}},
            })
            payload = json.loads(res["result"]["content"][0]["text"])
            self.assertEqual(payload["status"], "success")
            self.assertEqual(payload["response"]["name"], "Ink")

            # Verify new v0.5.0 operations dispatch cleanly
            for tname, targs in (
                ("krita_draw", {"action": "brush_stroke", "params": {"points": [[0, 0], [10, 10]]}}),
                ("krita_brush", {"action": "get_palette", "params": {"palette_name": "Default"}}),
                ("krita_import", {"kind": "list_shapes", "params": {"layer_name": "Vector"}}),
                ("krita_filter", {"action": "info", "params": {"filter_name": "gaussian blur"}}),
                ("krita_batch", {"steps": [{"action": "list_layers", "params": {}}]}),
            ):
                r = handle_rpc_request({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": tname, "arguments": targs}})
                self.assertIn("result", r)

    def test_create_kra_fallback_zip(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            out_kra = Path(tmp_dir) / "sample.kra"
            with patch("krita_mcp.server.shutil.which", return_value=None):
                res = krita_create_kra(str(out_kra), width=320, height=240, title="Test")
            self.assertEqual(res["status"], "created")
            self.assertTrue(out_kra.is_file())
            with zipfile.ZipFile(out_kra, "r") as zf:
                self.assertIn("mimetype", zf.namelist())
                self.assertIn("maindoc.xml", zf.namelist())

    def test_export_mocked(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            kra_file = Path(tmp_dir) / "in.kra"
            kra_file.write_bytes(b"PK")
            out_png = Path(tmp_dir) / "out.png"
            with patch("krita_mcp.server.shutil.which", return_value="/usr/bin/krita"), patch(
                "krita_mcp.server.subprocess.run", return_value=MagicMock(returncode=0, stderr="")
            ):
                res = krita_export(str(kra_file), str(out_png))
            self.assertEqual(res["status"], "exported")


if __name__ == "__main__":
    unittest.main()
