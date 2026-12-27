from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Callable, Optional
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
    _tool("krita_list_documents", "List all open documents in the running Krita GUI", {
        "bridge_url": {"type": "string", "default": DEFAULT_BRIDGE_URL},
    }),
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
    _tool("krita_set_layer_properties", "Update visibility, opacity (0-255), or lock state of a named layer", {
        "name": {"type": "string"},
        "visible": {"type": "boolean"},
        "opacity": {"type": "integer"},
        "locked": {"type": "boolean"},
    }, ["name"]),
    _tool("krita_add_svg_layer", "Import SVG markup as a new vector layer in the active Krita document", {
        "name": {"type": "string", "default": "SVG Layer"},
        "svg_content": {"type": "string"},
    }, ["svg_content"]),
    _tool("krita_list_brushes", "Search available Krita brush presets by keyword", {
        "query": {"type": "string", "default": ""},
        "limit": {"type": "integer", "default": 30},
    }),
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
    _tool("krita_apply_filter", "Apply a Krita filter (e.g. gaussian blur, sharpen, invert) to the active layer", {
        "filter_name": {"type": "string"},
        "config": {"type": "object", "default": {}},
    }, ["filter_name"]),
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
    "krita_new_document": "new_document",
    "krita_open_document": "open_document",
    "krita_save_document": "save_document",
    "krita_export_active": "export_active",
    "krita_list_layers": "list_layers",
    "krita_add_layer": "add_layer",
    "krita_set_layer_properties": "set_layer_properties",
    "krita_add_svg_layer": "add_svg_layer",
    "krita_list_brushes": "list_brushes",
    "krita_set_brush": "set_brush",
    "krita_draw_stroke": "draw_stroke",
    "krita_draw_shape": "draw_shape",
    "krita_apply_filter": "apply_filter",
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
                "serverInfo": {"name": "krita-mcp", "version": "0.2.0"},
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


def main() -> None:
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
