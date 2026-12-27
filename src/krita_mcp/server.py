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

import requests
from PIL import Image, ImageDraw

from xml.sax.saxutils import escape as _xml_escape


def _validate_bridge_url(bridge_url: str) -> str:
    url = (bridge_url or "").strip().rstrip("/")
    if not (url.startswith("http://127.0.0.1") or url.startswith("http://localhost")):
        raise ValueError("bridge_url must target localhost or 127.0.0.1")
    return url

TOOLS = [
    {
        "name": "krita_status",
        "description": "Check Krita installation and live GUI bridge status",
        "inputSchema": {
            "type": "object",
            "properties": {"bridge_url": {"type": "string", "default": "http://127.0.0.1:5731"}},
        },
    },
    {
        "name": "krita_create_kra",
        "description": "Create a new Krita .kra project archive",
        "inputSchema": {
            "type": "object",
            "properties": {
                "out_path": {"type": "string"},
                "width": {"type": "integer", "default": 1280},
                "height": {"type": "integer", "default": 720},
                "title": {"type": "string", "default": "BingoOS Artwork"},
                "bg_hex": {"type": "string", "default": "#FAF8F2"},
            },
            "required": ["out_path"],
        },
    },
    {
        "name": "krita_export",
        "description": "Export a .kra file to PNG/JPG/etc. using Krita CLI headlessly",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kra_path": {"type": "string"},
                "out_path": {"type": "string"},
            },
            "required": ["kra_path", "out_path"],
        },
    },
    {
        "name": "krita_live_command",
        "description": "Send commands (list_documents, new_document, export_active) to the Krita GUI bridge",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string"},
                "params": {"type": "object"},
                "bridge_url": {"type": "string", "default": "http://127.0.0.1:5731"},
            },
            "required": ["action"],
        },
    },
]

def krita_status(bridge_url: str = "http://127.0.0.1:5731") -> dict:
    krita_path = shutil.which("krita")
    version = ""
    if krita_path:
        try:
            result = subprocess.run(
                [krita_path, "--version"], capture_output=True, text=True, timeout=5
            )
            version = result.stdout.strip() or result.stderr.strip()
        except subprocess.TimeoutExpired:
            version = ""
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
    title: str = "BingoOS Artwork",
    bg_hex: str = "#FAF8F2",
) -> dict:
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


def krita_export(kra_path: str, out_path: str) -> dict:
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
    action: str, params: Optional[dict] = None, bridge_url: str = "http://127.0.0.1:5731"
) -> dict:
    payload = {"action": action, "params": params or {}}
    try:
        base = _validate_bridge_url(bridge_url)
        resp = requests.post(f"{base}/command", json=payload, timeout=5)
        return {"status": "success", "response": resp.json()}
    except Exception as e:
        return {"status": "offline", "error": str(e)}


def handle_rpc_request(req: dict) -> Optional[dict]:
    method = req.get("method")
    params = req.get("params", {})

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req.get("id"),
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "bingo-krita-mcp", "version": "1.0.0"},
            },
        }

    if method == "notifications/initialized":
        return None

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name")
        tool_args = params.get("arguments", {})

        if tool_name == "krita_status":
            result = krita_status(bridge_url=tool_args.get("bridge_url", "http://127.0.0.1:5731"))
        elif tool_name == "krita_create_kra":
            result = krita_create_kra(
                out_path=tool_args.get("out_path"),
                width=tool_args.get("width", 1280),
                height=tool_args.get("height", 720),
                title=tool_args.get("title", "BingoOS Artwork"),
                bg_hex=tool_args.get("bg_hex", "#FAF8F2"),
            )
        elif tool_name == "krita_export":
            result = krita_export(kra_path=tool_args.get("kra_path"), out_path=tool_args.get("out_path"))
        elif tool_name == "krita_live_command":
            result = krita_live_command(
                action=tool_args.get("action"),
                params=tool_args.get("params"),
                bridge_url=tool_args.get("bridge_url", "http://127.0.0.1:5731"),
            )
        else:
            return {"jsonrpc": "2.0", "id": req.get("id"), "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"}}

        return {"jsonrpc": "2.0", "id": req.get("id"), "result": {"content": [{"type": "text", "text": json.dumps(result)}]}}

    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            resp = handle_rpc_request(req)
            print(json.dumps(resp))
            sys.stdout.flush()
        except json.JSONDecodeError:
            print(json.dumps({"jsonrpc": "2.0", "error": {"code": -32700, "message": "Parse error"}}))
            sys.stdout.flush()
        except Exception:
            print(json.dumps({"jsonrpc": "2.0", "error": {"code": -32603, "message": "Internal error"}}))
            sys.stdout.flush()


if __name__ == "__main__":
    main()