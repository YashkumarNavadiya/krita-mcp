from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

from krita_mcp.http_transport import serve_http
from typing import Optional
from xml.sax.saxutils import escape as _xml_escape

import requests
from PIL import Image, ImageDraw

logger = logging.getLogger("krita_mcp")
DEFAULT_BRIDGE_URL = "http://127.0.0.1:5731"


def _check_allowed_path(path: str) -> Path:
    resolved = Path(path).expanduser().resolve()
    roots_raw = os.environ.get("KRITA_MCP_ALLOWED_ROOTS", "").strip()
    if not roots_raw:
        return resolved
    roots = [Path(r).expanduser().resolve() for r in roots_raw.split(os.pathsep) if r.strip()]
    for root in roots:
        if resolved == root or root in resolved.parents:
            return resolved
    raise PermissionError(f"Path '{resolved}' is outside KRITA_MCP_ALLOWED_ROOTS")


def _validate_bridge_url(bridge_url: str) -> str:
    url = (bridge_url or "").strip().rstrip("/")
    if not (url.startswith("http://127.0.0.1") or url.startswith("http://localhost")):
        raise ValueError("bridge_url must target localhost or 127.0.0.1")
    return url


TOOLS: list[dict[str, Any]] = [
    {
        "name": "krita_status",
        "description": "Check Krita CLI, version, and live bridge health",
        "inputSchema": {
            "type": "object",
            "properties": {
                "bridge_url": {
                    "type": "string",
                    "default": "http://127.0.0.1:5731"
                }
            }
        }
    },
    {
        "name": "krita_file",
        "description": "Document & headless file ops: create_kra, export, convert_batch, launch_gui, list_documents, get_info, new, open, save, close, set_active, export_active",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "create_kra",
                        "export",
                        "convert_batch",
                        "launch_gui",
                        "list_documents",
                        "get_info",
                        "new",
                        "open",
                        "save",
                        "close",
                        "set_active",
                        "export_active"
                    ]
                },
                "params": {
                    "type": "object",
                    "default": {}
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "krita_preview",
        "description": "Get a compact base64 PNG canvas preview for visual inspection",
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_width": {
                    "type": "integer",
                    "default": 512
                }
            }
        }
    },
    {
        "name": "krita_layer",
        "description": "Layer & mask ops: list, add, add_fill, add_clone, delete, duplicate, reorder, set_active, set_properties, set_blending, add_mask, merge_down, flatten, clear, export_all",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list",
                        "add",
                        "add_fill",
                        "add_clone",
                        "delete",
                        "duplicate",
                        "reorder",
                        "set_active",
                        "set_properties",
                        "set_blending",
                        "add_mask",
                        "merge_down",
                        "flatten",
                        "clear",
                        "export_all"
                    ]
                },
                "params": {
                    "type": "object",
                    "default": {}
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "krita_import",
        "description": "Import/edit vector & raster layers: svg, text, image, list_shapes, edit_shape",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {
                    "type": "string",
                    "enum": [
                        "svg",
                        "text",
                        "image",
                        "list_shapes",
                        "edit_shape"
                    ]
                },
                "params": {
                    "type": "object",
                    "default": {}
                }
            },
            "required": [
                "kind"
            ]
        }
    },
    {
        "name": "krita_draw",
        "description": "Paint/draw ops: brush_stroke (real brush engine), stroke, shape, fill, gradient, pick_color",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "brush_stroke",
                        "stroke",
                        "shape",
                        "fill",
                        "gradient",
                        "pick_color"
                    ]
                },
                "params": {
                    "type": "object",
                    "default": {}
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "krita_brush",
        "description": "Brushes, palettes & resources: list_brushes, set_brush, list_resources, get_palette, add_palette_color",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list_brushes",
                        "set_brush",
                        "list_resources",
                        "get_palette",
                        "add_palette_color"
                    ]
                },
                "params": {
                    "type": "object",
                    "default": {}
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "krita_selection",
        "description": "Selection ops: rect, ellipse, clear, invert",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "enum": [
                        "rect",
                        "ellipse",
                        "clear",
                        "invert"
                    ],
                    "default": "rect"
                },
                "x": {
                    "type": "integer",
                    "default": 0
                },
                "y": {
                    "type": "integer",
                    "default": 0
                },
                "width": {
                    "type": "integer",
                    "default": 100
                },
                "height": {
                    "type": "integer",
                    "default": 100
                }
            }
        }
    },
    {
        "name": "krita_transform",
        "description": "Canvas, view & layer geometry: resize_canvas, crop, transform_layer, set_guides, set_color_space, set_view",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "resize_canvas",
                        "crop",
                        "transform_layer",
                        "set_guides",
                        "set_color_space",
                        "set_view"
                    ]
                },
                "params": {
                    "type": "object",
                    "default": {}
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "krita_filter",
        "description": "Filter ops: list, info, apply (e.g. gaussian blur, sharpen, invert)",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list",
                        "info",
                        "apply"
                    ]
                },
                "params": {
                    "type": "object",
                    "default": {}
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "krita_animation",
        "description": "Animation timeline ops: set_settings, toggle_onion_skin, duplicate_frame, export",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "set_settings",
                        "toggle_onion_skin",
                        "duplicate_frame",
                        "export"
                    ]
                },
                "params": {
                    "type": "object",
                    "default": {}
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "krita_action",
        "description": "Krita menu actions & history: list, trigger, undo, redo",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": [
                        "list",
                        "trigger",
                        "undo",
                        "redo"
                    ]
                },
                "params": {
                    "type": "object",
                    "default": {}
                }
            },
            "required": [
                "action"
            ]
        }
    },
    {
        "name": "krita_batch",
        "description": "Execute multiple bridge actions in a single MCP call to save turns and tokens",
        "inputSchema": {
            "type": "object",
            "properties": {
                "steps": {
                    "type": "array",
                    "items": {
                        "type": "object"
                    }
                }
            },
            "required": [
                "steps"
            ]
        }
    }
]

PROMPTS: list[dict[str, Any]] = [
    {"name": "youtube_thumbnail", "description": "Create a 1280x720 YouTube thumbnail with safe-zone guides, background, and title text layer."},
    {"name": "cartoon_sprite_sheet", "description": "Prepare layered cartoon character parts and export transparent PNG sprites via krita_layer(export_all)."},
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


_GROUP_BRIDGE_MAP: dict[str, dict[str, str]] = {
    "krita_layer": {
        "list": "list_layers",
        "add": "add_layer",
        "add_fill": "add_fill_layer",
        "add_clone": "add_clone_layer",
        "delete": "delete_layer",
        "duplicate": "duplicate_layer",
        "reorder": "reorder_layer",
        "set_active": "set_active_layer",
        "set_properties": "set_layer_properties",
        "set_blending": "set_blending_mode",
        "add_mask": "add_mask",
        "merge_down": "merge_down",
        "flatten": "flatten_image",
        "clear": "clear_layer",
        "export_all": "export_all_layers",
    },
    "krita_import": {
        "svg": "add_svg_layer",
        "text": "add_text_layer",
        "image": "import_image_layer",
        "list_shapes": "list_vector_shapes",
        "edit_shape": "edit_vector_shape",
    },
    "krita_draw": {
        "brush_stroke": "brush_stroke",
        "stroke": "draw_stroke",
        "shape": "draw_shape",
        "fill": "fill_layer",
        "gradient": "draw_gradient",
        "pick_color": "pick_color",
    },
    "krita_brush": {
        "list_brushes": "list_brushes",
        "set_brush": "set_brush",
        "list_resources": "list_resources",
        "get_palette": "get_palette_colors",
        "add_palette_color": "add_palette_color",
    },
    "krita_transform": {
        "resize_canvas": "resize_canvas",
        "crop": "crop",
        "transform_layer": "transform_layer",
        "set_guides": "set_guides",
        "set_color_space": "set_color_space",
        "set_view": "set_view",
    },
    "krita_filter": {
        "list": "list_filters",
        "info": "get_filter_info",
        "apply": "apply_filter",
    },
    "krita_animation": {
        "set_settings": "set_animation_settings",
        "toggle_onion_skin": "toggle_onion_skin",
        "duplicate_frame": "duplicate_frame",
        "export": "export_animation",
    },
    "krita_action": {
        "list": "list_actions",
        "trigger": "trigger_action",
        "undo": "undo",
        "redo": "redo",
    },
}


def _dispatch_tool(tool_name: str, tool_args: dict[str, Any]) -> dict[str, Any]:
    if tool_name == "krita_status":
        return krita_status(bridge_url=str(tool_args.get("bridge_url", DEFAULT_BRIDGE_URL)))

    if tool_name == "krita_preview":
        return krita_live_command("get_canvas_preview", {"max_width": int(tool_args.get("max_width", 512))})

    if tool_name == "krita_selection":
        return krita_live_command("select_region", tool_args)

    if tool_name == "krita_batch":
        steps = tool_args.get("steps") or []
        return krita_live_command("batch", {"steps": steps})

    if tool_name == "krita_file":
        act = str(tool_args.get("action") or "")
        p = tool_args.get("params") or {}
        if act == "launch_gui":
            krita_bin = shutil.which("krita")
            if not krita_bin:
                raise RuntimeError("krita executable not found in PATH")
            env = os.environ.copy()
            if not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
                env["QT_QPA_PLATFORM"] = "offscreen"
            subprocess.Popen([krita_bin, "--nosplash"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
            return {"status": "launching", "krita_path": krita_bin}
        if act == "create_kra":
            return krita_create_kra(
                out_path=str(p["out_path"]),
                width=int(p.get("width", 1280)),
                height=int(p.get("height", 720)),
                title=str(p.get("title", "Krita Artwork")),
                bg_hex=str(p.get("bg_hex", "#FAF8F2")),
            )
        if act == "export":
            return krita_export(kra_path=str(p["kra_path"]), out_path=str(p["out_path"]))
        if act == "convert_batch":
            return krita_convert_batch([str(x) for x in (p.get("inputs") or [])], str(p["out_dir"]), str(p.get("ext", "png")))
        file_live = {
            "list_documents": "list_documents",
            "get_info": "get_document_info",
            "new": "new_document",
            "open": "open_document",
            "save": "save_document",
            "close": "close_document",
            "set_active": "set_active_document",
            "export_active": "export_active",
        }
        if act in file_live:
            return krita_live_command(file_live[act], p)
        raise ValueError(f"Unknown krita_file action: {act}")

    if tool_name in _GROUP_BRIDGE_MAP:
        key = str(tool_args.get("kind" if tool_name == "krita_import" else "action") or "")
        sub_map = _GROUP_BRIDGE_MAP[tool_name]
        if key not in sub_map:
            raise ValueError(f"Unknown {tool_name} operation: {key}")
        return krita_live_command(sub_map[key], tool_args.get("params") or {})

    raise ValueError(f"Unknown tool: {tool_name}")


def handle_rpc_request(req: dict[str, Any]) -> Optional[dict[str, Any]]:
    method = req.get("method")
    params = req.get("params", {}) or {}

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req.get("id"),
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}, "prompts": {}, "resources": {}},
                "serverInfo": {"name": "krita-mcp", "version": "0.4.0"},
            },
        }
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"tools": TOOLS}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"prompts": PROMPTS}}
    if method == "prompts/get":
        pname = str(params.get("name") or "")
        for pr in PROMPTS:
            if pr.get("name") == pname:
                return {
                    "jsonrpc": "2.0",
                    "id": req.get("id"),
                    "result": {"messages": [{"role": "user", "content": {"type": "text", "text": pr.get("description", pname)}}]},
                }
        return {"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32602, "message": f"Unknown prompt: {pname}"}}
    if method == "resources/list":
        return {
            "jsonrpc": "2.0",
            "id": req.get("id"),
            "result": {
                "resources": [
                    {
                        "uri": "krita://capabilities",
                        "name": "Krita MCP Capabilities",
                        "description": "Grouped tool map and live bridge endpoint info",
                        "mimeType": "application/json",
                    }
                ]
            },
        }
    if method == "resources/read":
        uri = str(params.get("uri") or "")
        if uri == "krita://capabilities":
            payload = {"bridge_url": DEFAULT_BRIDGE_URL, "tools": [t["name"] for t in TOOLS], "groups": _GROUP_BRIDGE_MAP}
            return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"contents": [{"uri": uri, "mimeType": "application/json", "text": json.dumps(payload, indent=2)}]}}
        return {"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32602, "message": f"Unknown resource: {uri}"}}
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
    parser = argparse.ArgumentParser(add_help=True)
    parser.add_argument("--http", action="store_true", help="Run Streamable HTTP transport instead of stdio")
    parser.add_argument("--host", default=os.environ.get("MCP_HTTP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MCP_HTTP_PORT", "8000")))
    args, _ = parser.parse_known_args()
    if args.http or os.environ.get("MCP_TRANSPORT", "").strip().lower() == "http":
        serve_http(server_name="krita-mcp", tools_count=len(TOOLS), rpc_handler=handle_rpc_request, host=args.host, port=args.port)
        return
    if "--install-plugin" in sys.argv[1:]:
        print(json.dumps(install_plugin(), indent=2))
        return
    level_name = os.environ.get("LOG_LEVEL", "WARNING").upper()
    if "--log-level" in sys.argv:
        idx = sys.argv.index("--log-level")
        if idx + 1 < len(sys.argv):
            level_name = sys.argv[idx + 1].upper()
    logging.basicConfig(stream=sys.stderr, level=getattr(logging, level_name, logging.WARNING), format="%(levelname)s:%(name)s:%(message)s")
    logger.info("Starting krita-mcp stdio server")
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
