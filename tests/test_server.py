import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import MagicMock, patch

from krita_mcp.server import (
    handle_rpc_request,
    krita_create_kra,
    krita_export,
)


class TestKritaMCP(unittest.TestCase):
    def test_initialize_and_tools_list(self):
        init_res = handle_rpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_res["result"]["serverInfo"]["name"], "bingo-krita-mcp")

        tools_res = handle_rpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in tools_res["result"]["tools"]]
        self.assertIn("krita_status", names)
        self.assertIn("krita_create_kra", names)
        self.assertIn("krita_export", names)
        self.assertIn("krita_live_command", names)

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
