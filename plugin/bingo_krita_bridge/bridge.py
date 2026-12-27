"""BingoOS Krita Bridge Plugin (runs inside Krita's embedded Python)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from krita import Extension, Krita
from PyQt6.QtCore import QByteArray, QPointF
from PyQt6.QtGui import QColor, QImage, QPainter, QPen

BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 5731


def _find_node(root: Any, name: str) -> Any:
    if root.name() == name:
        return root
    for child in root.childNodes():
        found = _find_node(child, name)
        if found is not None:
            return found
    return None


def _serialize_nodes(node: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for child in node.childNodes():
        items.append(
            {
                "name": child.name(),
                "type": child.type(),
                "visible": bool(child.visible()),
                "opacity": int(child.opacity()),
                "locked": bool(child.locked()),
                "children": _serialize_nodes(child),
            }
        )
    return items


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
        doc = app.activeDocument() if app else None

        try:
            if action == "list_documents":
                docs = [
                    {"name": d.name(), "width": d.width(), "height": d.height(), "color_depth": d.colorDepth()}
                    for d in app.documents()
                ]
                self._send_json(200, {"status": "ok", "documents": docs})
                return

            if action == "new_document":
                w = int(params.get("width", 1280))
                h = int(params.get("height", 720))
                name = str(params.get("name", "BingoOS Canvas"))
                res = float(params.get("resolution", 120.0))
                new_doc = app.createDocument(w, h, name, "RGBA", "U8", "", res)
                if app.activeWindow():
                    app.activeWindow().addView(new_doc)
                self._send_json(200, {"status": "created", "name": name, "width": w, "height": h})
                return

            if action == "open_document":
                file_path = str(params.get("file_path") or "")
                opened = app.openDocument(file_path)
                if opened and app.activeWindow():
                    app.activeWindow().addView(opened)
                self._send_json(200, {"status": "opened" if opened else "failed", "file_path": file_path})
                return

            if action == "save_document":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                out_path = str(params.get("file_path") or "")
                ok = doc.saveAs(out_path) if out_path else doc.save()
                self._send_json(200, {"status": "saved" if ok else "failed", "file_path": out_path or doc.fileName()})
                return

            if action == "export_active":
                out_path = str(params.get("out_path") or "")
                if doc is None or not out_path:
                    self._send_json(400, {"error": "activeDocument and out_path required"})
                    return
                doc.setBatchmode(True)
                ok = doc.exportImage(out_path, app.createInfoObject())
                self._send_json(200, {"status": "exported" if ok else "failed", "out_path": out_path})
                return

            if action == "list_layers":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                self._send_json(200, {"status": "ok", "layers": _serialize_nodes(doc.rootNode())})
                return

            if action == "add_layer":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                name = str(params.get("name", "Layer"))
                ltype = str(params.get("layer_type", "paintlayer"))
                opacity = max(0, min(255, int(params.get("opacity", 255))))
                node = doc.createNode(name, ltype)
                node.setOpacity(opacity)
                doc.rootNode().addChildNode(node, None)
                doc.refreshProjection()
                self._send_json(200, {"status": "added", "name": name, "layer_type": ltype, "opacity": opacity})
                return

            if action == "set_layer_properties":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                name = str(params.get("name") or "")
                node = _find_node(doc.rootNode(), name)
                if node is None:
                    self._send_json(404, {"error": f"Layer not found: {name}"})
                    return
                if "visible" in params and params["visible"] is not None:
                    node.setVisible(bool(params["visible"]))
                if "opacity" in params and params["opacity"] is not None:
                    node.setOpacity(max(0, min(255, int(params["opacity"]))))
                if "locked" in params and params["locked"] is not None:
                    node.setLocked(bool(params["locked"]))
                doc.refreshProjection()
                self._send_json(200, {"status": "updated", "name": name})
                return

            if action == "add_svg_layer":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                name = str(params.get("name", "SVG Layer"))
                svg_content = str(params.get("svg_content") or "")
                vlayer = doc.createVectorLayer(name)
                doc.rootNode().addChildNode(vlayer, None)
                shapes = vlayer.addShapesFromSvg(svg_content)
                doc.refreshProjection()
                self._send_json(200, {"status": "added", "name": name, "shapes_count": len(shapes)})
                return

            if action == "list_brushes":
                query = str(params.get("query") or "").lower()
                limit = int(params.get("limit", 30))
                presets = app.resources("preset")
                names = sorted(k for k in presets.keys() if not query or query in k.lower())[:limit]
                self._send_json(200, {"status": "ok", "brushes": names})
                return

            if action == "set_brush":
                view = app.activeWindow().activeView() if app.activeWindow() else None
                if view is None:
                    self._send_json(400, {"error": "No active view"})
                    return
                preset_name = str(params.get("preset_name") or "")
                if preset_name:
                    presets = app.resources("preset")
                    if preset_name in presets:
                        view.activateResource(presets[preset_name])
                if params.get("brush_size"):
                    view.setBrushSize(float(params["brush_size"]))
                if params.get("color_hex"):
                    c = QColor(str(params["color_hex"]))
                    mc = view.foregroundColor()
                    mc.setComponents([c.blueF(), c.greenF(), c.redF(), c.alphaF()])
                    view.setForeGroundColor(mc)
                self._send_json(200, {"status": "updated", "preset_name": preset_name})
                return

            if action in {"draw_stroke", "draw_shape"}:
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                layer_name = str(params.get("layer_name") or "")
                node = _find_node(doc.rootNode(), layer_name) if layer_name else doc.activeNode()
                if node is None:
                    self._send_json(404, {"error": "Target paint layer not found"})
                    return
                w, h = doc.width(), doc.height()
                raw_bytes = node.pixelData(0, 0, w, h)
                qimg = QImage(raw_bytes, w, h, QImage.Format.Format_ARGB32)
                painter = QPainter(qimg)
                color = QColor(str(params.get("color_hex", "#1C2026")))
                pen = QPen(color, float(params.get("stroke_width", 4.0)))
                painter.setPen(pen)
                if action == "draw_stroke":
                    pts = params.get("points") or []
                    for i in range(len(pts) - 1):
                        p1, p2 = pts[i], pts[i + 1]
                        painter.drawLine(QPointF(float(p1[0]), float(p1[1])), QPointF(float(p2[0]), float(p2[1])))
                else:
                    shape = str(params.get("shape", "rect"))
                    x, y = float(params.get("x", 0)), float(params.get("y", 0))
                    sw, sh = float(params.get("width", 100)), float(params.get("height", 100))
                    if params.get("fill_hex"):
                        painter.setBrush(QColor(str(params["fill_hex"])))
                    if shape == "ellipse":
                        painter.drawEllipse(int(x), int(y), int(sw), int(sh))
                    elif shape == "line":
                        painter.drawLine(int(x), int(y), int(x + sw), int(y + sh))
                    else:
                        painter.drawRect(int(x), int(y), int(sw), int(sh))
                painter.end()
                bits = qimg.bits()
                bits.setsize(qimg.sizeInBytes())
                node.setPixelData(QByteArray(bits.asstring()), 0, 0, w, h)
                doc.refreshProjection()
                self._send_json(200, {"status": "drawn", "action": action})
                return

            if action == "apply_filter":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                filter_name = str(params.get("filter_name") or "")
                flt = app.filter(filter_name)
                if flt is None:
                    self._send_json(404, {"error": f"Filter not found: {filter_name}"})
                    return
                cfg = flt.configuration()
                for k, v in (params.get("config") or {}).items():
                    cfg.setProperty(k, v)
                flt.setConfiguration(cfg)
                node = doc.activeNode()
                ok = flt.apply(node, 0, 0, doc.width(), doc.height())
                doc.refreshProjection()
                self._send_json(200, {"status": "applied" if ok else "failed", "filter_name": filter_name})
                return

            if action == "export_animation":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                out_dir = str(params.get("out_dir") or "")
                start_f = int(params.get("start_frame", 0))
                end_f = int(params.get("end_frame", doc.fullClipRangeEndTime()))
                doc.setBatchmode(True)
                ok = doc.exportImage(f"{out_dir}/frame_.png", app.createInfoObject())
                self._send_json(200, {"status": "exported" if ok else "failed", "out_dir": out_dir, "start_frame": start_f, "end_frame": end_f})
                return

            self._send_json(400, {"error": f"Unknown action: {action}"})
        except Exception as exc:
            self._send_json(500, {"error": str(exc)})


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
