"""BingoOS Krita Bridge Plugin (runs inside Krita's embedded Python)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from krita import Extension, Krita

BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 5731


class _BridgeHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, code: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            app = Krita.instance()
            docs = app.documents() if app else []
            self._send_json(200, {"status": "ok", "documents": len(docs)})
            return
        self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if self.path != "/command":
            self._send_json(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            req = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            self._send_json(400, {"error": str(exc)})
            return

        action = str(req.get("action") or "")
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        app = Krita.instance()

        if action == "list_documents":
            docs = [{"name": d.name(), "width": d.width(), "height": d.height()} for d in app.documents()]
            self._send_json(200, {"status": "ok", "documents": docs})
            return

        if action == "new_document":
            w = int(params.get("width", 1280))
            h = int(params.get("height", 720))
            name = str(params.get("name", "BingoOS Canvas"))
            doc = app.createDocument(w, h, name, "RGBA", "U8", "", 120.0)
            app.activeWindow().addView(doc)
            self._send_json(200, {"status": "created", "name": name, "width": w, "height": h})
            return

        if action == "export_active":
            doc = app.activeDocument()
            out_path = str(params.get("out_path") or "")
            if doc is None or not out_path:
                self._send_json(400, {"error": "activeDocument and out_path required"})
                return
            doc.setBatchmode(True)
            ok = doc.exportImage(out_path, app.createInfoObject())
            self._send_json(200, {"status": "exported" if ok else "failed", "out_path": out_path})
            return

        self._send_json(400, {"error": f"Unknown action: {action}"})


class BingoKritaExtension(Extension):
    def __init__(self, parent: Any) -> None:
        super().__init__(parent)
        self._server: HTTPServer | None = None
        self._thread: threading.Thread | None = None

    def setup(self) -> None:
        if self._server is not None:
            return
        try:
            self._server = HTTPServer((BRIDGE_HOST, BRIDGE_PORT), _BridgeHandler)
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()
        except OSError:
            self._server = None

    def createActions(self, window: Any) -> None:
        return


def register_bridge() -> None:
    Krita.instance().addExtension(BingoKritaExtension(Krita.instance()))
