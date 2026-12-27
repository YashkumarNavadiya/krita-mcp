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
    def test_initialize_and_18_tools_listed(self):
        init_res = handle_rpc_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(init_res["result"]["serverInfo"]["name"], "krita-mcp")

        tools_res = handle_rpc_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        names = [t["name"] for t in tools_res["result"]["tools"]]
        self.assertEqual(len(TOOLS), 51)
        for expected in (
            "krita_status",
            "krita_create_kra",
            "krita_export",
            "krita_convert_batch",
            "krita_list_documents",
            "krita_get_document_info",
            "krita_get_canvas_preview",
            "krita_export_all_layers",
            "krita_add_text_layer",
            "krita_draw_gradient",
            "krita_clear_layer",
            "krita_set_guides",
            "krita_set_color_space",
            "krita_undo",
            "krita_redo",
            "krita_toggle_onion_skin",
            "krita_duplicate_frame",
            "krita_reorder_layer",
            "krita_set_active_layer",
            "krita_new_document",
            "krita_list_layers",
            "krita_add_layer",
            "krita_delete_layer",
            "krita_duplicate_layer",
            "krita_set_blending_mode",
            "krita_add_mask",
            "krita_merge_down",
            "krita_flatten_image",
            "krita_add_svg_layer",
            "krita_import_image_layer",
            "krita_fill_layer",
            "krita_pick_color",
            "krita_list_brushes",
            "krita_list_resources",
            "krita_list_filters",
            "krita_list_actions",
            "krita_trigger_action",
            "krita_set_brush",
            "krita_draw_stroke",
            "krita_draw_shape",
            "krita_select_region",
            "krita_resize_canvas",
            "krita_crop",
            "krita_transform_layer",
            "krita_apply_filter",
            "krita_set_animation_settings",
            "krita_export_animation",
        ):
            self.assertIn(expected, names)

    def test_live_tool_call_dispatches_cleanly(self):
        with patch("krita_mcp.server.requests.post") as mock_post:
            mock_post.return_value.json.return_value = {"status": "added", "name": "Ink"}
            res = handle_rpc_request({
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "krita_add_layer", "arguments": {"name": "Ink", "layer_type": "paintlayer"}},
            })
            payload = json.loads(res["result"]["content"][0]["text"])
            self.assertEqual(payload["status"], "success")
            self.assertEqual(payload["response"]["name"], "Ink")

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
