from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Optional
from xml.sax.saxutils import escape as _xml_escape

import requests
from PIL import Image, ImageDraw

DEFAULT_BRIDGE_URL = "http://127.0.0.1:5731"


def _validate_bridge_url(bridge_url: str) -> str:
    url = (bridge_url or "").strip().rstrip("/")
    if not (url.startswith("http://127.0.0.1") or url.startswith("http://localhost")):
        raise ValueError("bridge_url must target localhost or 127.0.0.1")
    return url


def _tool(name: str, description: str, properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return {"name": name, "description": description, "inputSchema": schema}


TOOLS: list[dict[str, Any]] = [
    _tool("krita_status", "Check Krita CLI installation, version, and live GUI bridge status", {
        "bridge_url": {"type": "string", "default": DEFAULT_BRIDGE_URL},
    }),
    _tool("krita_create_kra", "Create a new native Krita .kra project archive headlessly", {
        "out_path": {"type": "string"},
        "width": {"type": "integer", "default": 1280},
        "height": {"type": "integer", "default": 720},
        "title": {"type": "string", "default": "Krita Artwork"},
        "bg_hex": {"type": "string", "default": "#FAF8F2"},
    }, ["out_path"]),
    _tool("krita_export", "Export a .kra file to PNG/JPG/WEBP/PDF headlessly via Krita CLI", {
        "kra_path": {"type": "string"},
        "out_path": {"type": "string"},
    }, ["kra_path", "out_path"]),
    _tool("krita_convert_batch", "Batch-export multiple .kra/.svg/.png files headlessly via Krita CLI", {
        "inputs": {"type": "array", "items": {"type": "string"}},
        "out_dir": {"type": "string"},
        "ext": {"type": "string", "default": "png"},
    }, ["inputs", "out_dir"]),
    _tool("krita_list_documents", "List all open documents in the running Krita GUI", {
        "bridge_url": {"type": "string", "default": DEFAULT_BRIDGE_URL},
    }),
    _tool("krita_get_document_info", "Get detailed metadata (dimensions, color model, FPS, active layer) of the active document", {
        "bridge_url": {"type": "string", "default": DEFAULT_BRIDGE_URL},
    }),
    _tool("krita_get_canvas_preview", "Return a downscaled PNG preview (base64) of the active canvas for visual inspection", {
        "max_width": {"type": "integer", "default": 640},
    }),
    _tool("krita_export_all_layers", "Export every top-level layer as a separate transparent PNG sprite into out_dir", {
        "out_dir": {"type": "string"},
        "prefix": {"type": "string", "default": ""},
    }, ["out_dir"]),
    _tool("krita_new_document", "Create and open a new canvas in the running Krita GUI", {
        "width": {"type": "integer", "default": 1280},
        "height": {"type": "integer", "default": 720},
        "name": {"type": "string", "default": "Krita Canvas"},
        "resolution": {"type": "number", "default": 120.0},
    }),
    _tool("krita_open_document", "Open an existing .kra, .png, or .svg file in Krita GUI", {
        "file_path": {"type": "string"},
    }, ["file_path"]),
    _tool("krita_save_document", "Save the active document in Krita GUI (optional Save As path)", {
        "file_path": {"type": "string", "default": ""},
    }),
    _tool("krita_export_active", "Export the active live document in Krita GUI to an image file", {
        "out_path": {"type": "string"},
    }, ["out_path"]),
    _tool("krita_list_layers", "List the full layer hierarchy of the active Krita document", {
        "bridge_url": {"type": "string", "default": DEFAULT_BRIDGE_URL},
    }),
    _tool("krita_add_layer", "Add a paintlayer, vectorlayer, or grouplayer to the active document", {
        "name": {"type": "string", "default": "New Layer"},
        "layer_type": {"type": "string", "enum": ["paintlayer", "vectorlayer", "grouplayer"], "default": "paintlayer"},
        "opacity": {"type": "integer", "default": 255},
    }),
    _tool("krita_delete_layer", "Delete a named layer from the active Krita document", {
        "name": {"type": "string"},
    }, ["name"]),
    _tool("krita_set_layer_properties", "Update visibility, opacity (0-255), or lock state of a named layer", {
        "name": {"type": "string"},
        "visible": {"type": "boolean"},
        "opacity": {"type": "integer"},
        "locked": {"type": "boolean"},
    }, ["name"]),
    _tool("krita_set_blending_mode", "Set blending mode (normal, multiply, screen, overlay, addition, etc.) on a layer", {
        "name": {"type": "string"},
        "blending_mode": {"type": "string"},
    }, ["name", "blending_mode"]),
    _tool("krita_add_mask", "Add a transparency mask or filter mask to a layer", {
        "layer_name": {"type": "string", "default": ""},
        "mask_name": {"type": "string", "default": "Mask"},
        "mask_type": {"type": "string", "enum": ["transparencymask", "filtermask"], "default": "transparencymask"},
        "filter_name": {"type": "string", "default": ""},
    }),
    _tool("krita_merge_down", "Merge the named or active layer down into the layer below it", {
        "name": {"type": "string", "default": ""},
    }),
    _tool("krita_flatten_image", "Flatten all layers in the active Krita document", {
        "bridge_url": {"type": "string", "default": DEFAULT_BRIDGE_URL},
    }),
    _tool("krita_add_svg_layer", "Import SVG markup as a new vector layer in the active Krita document", {
        "name": {"type": "string", "default": "SVG Layer"},
        "svg_content": {"type": "string"},
    }, ["svg_content"]),
    _tool("krita_import_image_layer", "Import a PNG/JPG/WebP image file as a new paint layer in the active document", {
        "file_path": {"type": "string"},
        "layer_name": {"type": "string", "default": "Imported Image"},
    }, ["file_path"]),
    _tool("krita_duplicate_layer", "Duplicate a named or active layer", {
        "name": {"type": "string", "default": ""},
        "new_name": {"type": "string", "default": ""},
    }),
    _tool("krita_fill_layer", "Fill the named or active paint layer with a solid color (#RRGGBB)", {
        "color_hex": {"type": "string", "default": "#FFFFFF"},
        "layer_name": {"type": "string", "default": ""},
    }),
    _tool("krita_pick_color", "Sample the RGBA/hex color at pixel coordinates (x, y) on the active canvas", {
        "x": {"type": "integer"},
        "y": {"type": "integer"},
    }, ["x", "y"]),
    _tool("krita_list_brushes", "Search available Krita brush presets by keyword", {
        "query": {"type": "string", "default": ""},
        "limit": {"type": "integer", "default": 30},
    }),
    _tool("krita_list_resources", "Search Krita gradients, palettes, patterns, workspaces, or presets", {
        "resource_type": {"type": "string", "enum": ["gradient", "palette", "pattern", "workspace", "preset"], "default": "gradient"},
        "query": {"type": "string", "default": ""},
        "limit": {"type": "integer", "default": 30},
    }),
    _tool("krita_list_filters", "List available Krita image filters", {
        "query": {"type": "string", "default": ""},
        "limit": {"type": "integer", "default": 50},
    }),
    _tool("krita_list_actions", "Search all built-in Krita GUI menu/shortcut actions", {
        "query": {"type": "string", "default": ""},
        "limit": {"type": "integer", "default": 50},
    }),
    _tool("krita_trigger_action", "Trigger any built-in Krita action by name (e.g. edit_undo, mirror_canvas)", {
        "action_name": {"type": "string"},
    }, ["action_name"]),
    _tool("krita_set_brush", "Select active Krita brush preset, brush size, and foreground color (#RRGGBB)", {
        "preset_name": {"type": "string", "default": ""},
        "brush_size": {"type": "number"},
        "color_hex": {"type": "string"},
    }),
    _tool("krita_draw_stroke", "Draw a polyline stroke onto the active or named paint layer", {
        "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
        "color_hex": {"type": "string", "default": "#1C2026"},
        "stroke_width": {"type": "number", "default": 4.0},
        "layer_name": {"type": "string", "default": ""},
    }, ["points"]),
    _tool("krita_draw_shape", "Draw a rectangle, ellipse, or line on the active or named paint layer", {
        "shape": {"type": "string", "enum": ["rect", "ellipse", "line"], "default": "rect"},
        "x": {"type": "number"},
        "y": {"type": "number"},
        "width": {"type": "number"},
        "height": {"type": "number"},
        "color_hex": {"type": "string", "default": "#1C2026"},
        "fill_hex": {"type": "string"},
        "stroke_width": {"type": "number", "default": 4.0},
        "layer_name": {"type": "string", "default": ""},
    }, ["x", "y", "width", "height"]),
    _tool("krita_select_region", "Create, invert, or clear a selection on the active document", {
        "mode": {"type": "string", "enum": ["rect", "ellipse", "clear", "invert"], "default": "rect"},
        "x": {"type": "integer", "default": 0},
        "y": {"type": "integer", "default": 0},
        "width": {"type": "integer", "default": 100},
        "height": {"type": "integer", "default": 100},
    }),
    _tool("krita_resize_canvas", "Resize the active document canvas dimensions", {
        "width": {"type": "integer"},
        "height": {"type": "integer"},
        "x_offset": {"type": "integer", "default": 0},
        "y_offset": {"type": "integer", "default": 0},
    }, ["width", "height"]),
    _tool("krita_crop", "Crop the active document to a bounding box", {
        "x": {"type": "integer"},
        "y": {"type": "integer"},
        "width": {"type": "integer"},
        "height": {"type": "integer"},
    }, ["x", "y", "width", "height"]),
    _tool("krita_transform_layer", "Move, scale, or rotate a named or active layer", {
        "name": {"type": "string", "default": ""},
        "dx": {"type": "integer", "default": 0},
        "dy": {"type": "integer", "default": 0},
        "scale_x": {"type": "number", "default": 1.0},
        "scale_y": {"type": "number", "default": 1.0},
        "rotate_deg": {"type": "number", "default": 0.0},
    }),
    _tool("krita_apply_filter", "Apply a Krita filter (e.g. gaussian blur, sharpen, invert) to the active layer", {
        "filter_name": {"type": "string"},
        "config": {"type": "object", "default": {}},
    }, ["filter_name"]),
    _tool("krita_set_animation_settings", "Configure FPS, clip range, current frame, or enable animation on active layer", {
        "fps": {"type": "integer"},
        "start_frame": {"type": "integer"},
        "end_frame": {"type": "integer"},
        "current_frame": {"type": "integer"},
        "add_keyframe": {"type": "boolean", "default": False},
    }),
    _tool("krita_add_text_layer", "Add editable vector text (titles, captions, speech labels) as a new vector layer", {
        "text": {"type": "string"},
        "x": {"type": "number", "default": 100},
        "y": {"type": "number", "default": 100},
        "font_size": {"type": "integer", "default": 36},
        "color_hex": {"type": "string", "default": "#1C2026"},
        "font_family": {"type": "string", "default": "Sans"},
        "name": {"type": "string", "default": "Text Layer"},
    }, ["text"]),
    _tool("krita_draw_gradient", "Draw a linear gradient fill across the named or active paint layer", {
        "x1": {"type": "number", "default": 0},
        "y1": {"type": "number", "default": 0},
        "x2": {"type": "number", "default": 1280},
        "y2": {"type": "number", "default": 720},
        "start_hex": {"type": "string", "default": "#070B12"},
        "end_hex": {"type": "string", "default": "#38BDF8"},
        "layer_name": {"type": "string", "default": ""},
    }),
    _tool("krita_clear_layer", "Clear all pixels on the named or active paint layer to transparent", {
        "layer_name": {"type": "string", "default": ""},
    }),
    _tool("krita_set_guides", "Set horizontal/vertical ruler guides (useful for 16:9 / 9:16 safe zones)", {
        "x_guides": {"type": "array", "items": {"type": "number"}, "default": []},
        "y_guides": {"type": "array", "items": {"type": "number"}, "default": []},
        "visible": {"type": "boolean", "default": True},
        "lock": {"type": "boolean", "default": False},
    }),
    _tool("krita_set_color_space", "Switch document color model (RGBA, CMYK, GRAYA), depth (U8, U16), and ICC profile", {
        "color_model": {"type": "string", "default": "RGBA"},
        "color_depth": {"type": "string", "default": "U8"},
        "profile": {"type": "string", "default": ""},
    }),
    _tool("krita_undo", "Undo N steps in the active document history", {
        "steps": {"type": "integer", "default": 1},
    }),
    _tool("krita_redo", "Redo N steps in the active document history", {
        "steps": {"type": "integer", "default": 1},
    }),
    _tool("krita_toggle_onion_skin", "Toggle onion skinning on/off for frame-by-frame animation", {
        "bridge_url": {"type": "string", "default": DEFAULT_BRIDGE_URL},
    }),
    _tool("krita_duplicate_frame", "Copy/advance animation frame state from src_frame to dst_frame", {
        "src_frame": {"type": "integer", "default": 0},
        "dst_frame": {"type": "integer", "default": 1},
    }),
    _tool("krita_reorder_layer", "Move a named or active layer up or down in the layer stack", {
        "name": {"type": "string", "default": ""},
        "direction": {"type": "string", "enum": ["up", "down"], "default": "up"},
    }),
    _tool("krita_set_active_layer", "Set the active target layer by name", {
        "name": {"type": "string"},
    }, ["name"]),
    _tool("krita_export_animation", "Export animation frames from the active animated Krita document", {
        "out_dir": {"type": "string"},
        "start_frame": {"type": "integer", "default": 0},
        "end_frame": {"type": "integer"},
    }, ["out_dir"]),
]


def krita_status(bridge_url: str = DEFAULT_BRIDGE_URL) -> dict[str, Any]:
    krita_path = shutil.which("krita")
    version = ""
    if krita_path:
        try:
            result = subprocess.run([krita_path, "--version"], capture_output=True, text=True, timeout=5)
            version = result.stdout.strip() or result.stderr.strip()
        except Exception:
            version = ""

    try:
        base = _validate_bridge_url(bridge_url)
        resp = requests.get(f"{base}/health", timeout=1.5)
        live_bridge_online = resp.status_code == 200
    except Exception:
        live_bridge_online = False

    return {
        "krita_installed": bool(krita_path),
        "krita_path": krita_path or "",
        "version": version,
        "live_bridge_online": live_bridge_online,
    }


def krita_create_kra(
    out_path: str,
    width: int = 1280,
    height: int = 720,
    title: str = "Krita Artwork",
    bg_hex: str = "#FAF8F2",
) -> dict[str, Any]:
    if not (64 <= width <= 8192):
        raise ValueError(f"width must be between 64 and 8192, got {width}")
    if not (64 <= height <= 8192):
        raise ValueError(f"height must be between 64 and 8192, got {height}")

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (width, height), bg_hex)
    draw = ImageDraw.Draw(img)
    draw.text((24, 24), title, fill=(28, 32, 38, 255))

    krita_bin = shutil.which("krita")
    if krita_bin:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_png = Path(tmp_dir) / "canvas.png"
            img.save(tmp_png, format="PNG")
            env = os.environ.copy()
            env.pop("DISPLAY", None)
            env.pop("WAYLAND_DISPLAY", None)
            env["QT_QPA_PLATFORM"] = "offscreen"
            proc = subprocess.run(
                [krita_bin, "--export", "--export-filename", str(out), str(tmp_png)],
                capture_output=True,
                text=True,
                timeout=60,
                env=env,
            )
            if proc.returncode == 0 and out.is_file():
                return {"status": "created", "kra_path": str(out), "width": width, "height": height}

    safe_title = _xml_escape(title.replace(" ", "_"))
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as kra:
        kra.writestr("mimetype", b"application/x-krita", compress_type=zipfile.ZIP_STORED)
        xml_content = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<DOC xmlns="http://www.calligra.org/DTD/krita" editor="Krita" syntaxVersion="2.0">\n'
            f'  <IMAGE width="{width}" height="{height}" name="{safe_title}" colorspacename="RGBA"/>\n'
            "  <layers>\n"
            '    <layer name="Background" nodetype="paintlayer" visible="1" opacity="255" filename="layer2"/>\n'
            "  </layers>\n"
            "</DOC>"
        )
        kra.writestr("maindoc.xml", xml_content)
        with kra.open("mergedimage.png", "w") as mf:
            img.save(mf, format="PNG")
        with kra.open("preview.png", "w") as pf:
            img.save(pf, format="PNG")

    return {"status": "created", "kra_path": str(out), "width": width, "height": height}


def krita_export(kra_path: str, out_path: str) -> dict[str, Any]:
    if not Path(kra_path).is_file():
        raise FileNotFoundError(f"KRA file not found: {kra_path}")
    krita_bin = shutil.which("krita")
    if not krita_bin:
        raise RuntimeError("krita executable not found in PATH")

    env = os.environ.copy()
    env.pop("DISPLAY", None)
    env.pop("WAYLAND_DISPLAY", None)
    env["QT_QPA_PLATFORM"] = "offscreen"

    result = subprocess.run(
        [krita_bin, "--export", "--export-filename", out_path, kra_path],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Krita export failed: {result.stderr}")

    return {"status": "exported", "out_path": out_path, "exists": Path(out_path).is_file()}


def krita_convert_batch(inputs: list[str], out_dir: str, ext: str = "png") -> dict[str, Any]:
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    clean_ext = ext.lstrip(".").lower() or "png"
    exported: list[str] = []
    for item in inputs:
        src = Path(item)
        dst = out_root / f"{src.stem}.{clean_ext}"
        krita_export(str(src), str(dst))
        exported.append(str(dst))
    return {"status": "exported", "count": len(exported), "outputs": exported}


def krita_live_command(
    action: str, params: Optional[dict[str, Any]] = None, bridge_url: str = DEFAULT_BRIDGE_URL
) -> dict[str, Any]:
    payload = {"action": action, "params": params or {}}
    try:
        base = _validate_bridge_url(bridge_url)
        resp = requests.post(f"{base}/command", json=payload, timeout=5)
        return {"status": "success", "response": resp.json()}
    except Exception as e:
        return {"status": "offline", "error": str(e)}


_LIVE_ACTIONS = {
    "krita_list_documents": "list_documents",
    "krita_get_document_info": "get_document_info",
    "krita_get_canvas_preview": "get_canvas_preview",
    "krita_export_all_layers": "export_all_layers",
    "krita_add_text_layer": "add_text_layer",
    "krita_draw_gradient": "draw_gradient",
    "krita_clear_layer": "clear_layer",
    "krita_set_guides": "set_guides",
    "krita_set_color_space": "set_color_space",
    "krita_undo": "undo",
    "krita_redo": "redo",
    "krita_toggle_onion_skin": "toggle_onion_skin",
    "krita_duplicate_frame": "duplicate_frame",
    "krita_reorder_layer": "reorder_layer",
    "krita_set_active_layer": "set_active_layer",
    "krita_new_document": "new_document",
    "krita_open_document": "open_document",
    "krita_save_document": "save_document",
    "krita_export_active": "export_active",
    "krita_list_layers": "list_layers",
    "krita_add_layer": "add_layer",
    "krita_delete_layer": "delete_layer",
    "krita_duplicate_layer": "duplicate_layer",
    "krita_set_layer_properties": "set_layer_properties",
    "krita_set_blending_mode": "set_blending_mode",
    "krita_add_mask": "add_mask",
    "krita_merge_down": "merge_down",
    "krita_flatten_image": "flatten_image",
    "krita_add_svg_layer": "add_svg_layer",
    "krita_import_image_layer": "import_image_layer",
    "krita_fill_layer": "fill_layer",
    "krita_pick_color": "pick_color",
    "krita_list_brushes": "list_brushes",
    "krita_list_resources": "list_resources",
    "krita_list_filters": "list_filters",
    "krita_list_actions": "list_actions",
    "krita_trigger_action": "trigger_action",
    "krita_set_brush": "set_brush",
    "krita_draw_stroke": "draw_stroke",
    "krita_draw_shape": "draw_shape",
    "krita_select_region": "select_region",
    "krita_resize_canvas": "resize_canvas",
    "krita_crop": "crop",
    "krita_transform_layer": "transform_layer",
    "krita_apply_filter": "apply_filter",
    "krita_set_animation_settings": "set_animation_settings",
    "krita_export_animation": "export_animation",
}


def _dispatch_tool(tool_name: str, tool_args: dict[str, Any]) -> dict[str, Any]:
    if tool_name == "krita_status":
        return krita_status(bridge_url=str(tool_args.get("bridge_url", DEFAULT_BRIDGE_URL)))
    if tool_name == "krita_create_kra":
        return krita_create_kra(
            out_path=str(tool_args["out_path"]),
            width=int(tool_args.get("width", 1280)),
            height=int(tool_args.get("height", 720)),
            title=str(tool_args.get("title", "Krita Artwork")),
            bg_hex=str(tool_args.get("bg_hex", "#FAF8F2")),
        )
    if tool_name == "krita_export":
        return krita_export(kra_path=str(tool_args["kra_path"]), out_path=str(tool_args["out_path"]))
    if tool_name == "krita_convert_batch":
        return krita_convert_batch(
            inputs=[str(x) for x in (tool_args.get("inputs") or [])],
            out_dir=str(tool_args["out_dir"]),
            ext=str(tool_args.get("ext", "png")),
        )
    if tool_name in _LIVE_ACTIONS:
        bridge_url = str(tool_args.get("bridge_url", DEFAULT_BRIDGE_URL))
        return krita_live_command(_LIVE_ACTIONS[tool_name], params=tool_args, bridge_url=bridge_url)
    raise ValueError(f"Unknown tool: {tool_name}")


def handle_rpc_request(req: dict[str, Any]) -> Optional[dict[str, Any]]:
    method = req.get("method")
    params = req.get("params", {}) or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req.get("id"),
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "krita-mcp", "version": "0.3.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"tools": TOOLS}}
    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        tool_args = params.get("arguments") or {}
        try:
            result = _dispatch_tool(tool_name, tool_args)
            return {
                "jsonrpc": "2.0",
                "id": req.get("id"),
                "result": {"content": [{"type": "text", "text": json.dumps(result)}]},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req.get("id"),
                "error": {"code": -32602, "message": str(exc)},
            }

    return {"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32601, "message": f"Method not found: {method}"}}


def install_plugin(pykrita_dir: Path | None = None, kritarc_path: Path | None = None) -> dict[str, Any]:
    """Install and auto-enable the Krita MCP Bridge plugin in Krita's user config."""
    plugin_src = Path(__file__).resolve().parent.parent.parent / "plugin"
    if not (plugin_src / "krita_mcp_bridge.desktop").is_file():
        raise FileNotFoundError(f"Plugin files not found at {plugin_src}")

    target_dir = pykrita_dir or (Path.home() / ".local" / "share" / "krita" / "pykrita")
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(plugin_src / "krita_mcp_bridge.desktop", target_dir / "krita_mcp_bridge.desktop")
    shutil.copytree(plugin_src / "krita_mcp_bridge", target_dir / "krita_mcp_bridge", dirs_exist_ok=True)

    rc_file = kritarc_path or (Path.home() / ".config" / "kritarc")
    rc_file.parent.mkdir(parents=True, exist_ok=True)
    lines = rc_file.read_text(encoding="utf-8").splitlines() if rc_file.is_file() else []
    if "[python]" not in lines:
        lines.extend(["", "[python]", "enable_krita_mcp_bridge=true"])
    else:
        idx = lines.index("[python]")
        updated = False
        for i in range(idx + 1, len(lines)):
            if lines[i].startswith("["):
                break
            if lines[i].startswith("enable_krita_mcp_bridge="):
                lines[i] = "enable_krita_mcp_bridge=true"
                updated = True
                break
        if not updated:
            lines.insert(idx + 1, "enable_krita_mcp_bridge=true")
    rc_file.write_text("\n".join(lines).lstrip("\n") + "\n", encoding="utf-8")

    return {"status": "installed", "pykrita_dir": str(target_dir), "kritarc": str(rc_file)}


def main() -> None:
    if "--install-plugin" in sys.argv[1:]:
        print(json.dumps(install_plugin(), indent=2))
        return
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            continue
        resp = handle_rpc_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
