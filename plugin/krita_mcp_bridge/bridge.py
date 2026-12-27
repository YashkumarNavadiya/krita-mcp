"""Krita MCP Bridge Plugin (runs inside Krita's embedded Python)."""

from __future__ import annotations

import json
import math
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from krita import Extension, Krita, Selection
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
                "blending_mode": str(child.blendingMode()),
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
            if action == "get_document_info":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                active_node = doc.activeNode()
                self._send_json(200, {
                    "status": "ok",
                    "name": doc.name(),
                    "file_name": doc.fileName(),
                    "width": doc.width(),
                    "height": doc.height(),
                    "resolution": doc.resolution(),
                    "color_model": doc.colorModel(),
                    "color_depth": doc.colorDepth(),
                    "fps": doc.framesPerSecond(),
                    "current_frame": doc.currentTime(),
                    "active_layer": active_node.name() if active_node else "",
                })
                return

            if action == "duplicate_layer":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                name = str(params.get("name") or "")
                node = _find_node(doc.rootNode(), name) if name else doc.activeNode()
                if node is None:
                    self._send_json(404, {"error": "Layer not found"})
                    return
                dup = node.duplicate()
                if params.get("new_name"):
                    dup.setName(str(params["new_name"]))
                doc.rootNode().addChildNode(dup, node)
                doc.refreshProjection()
                self._send_json(200, {"status": "duplicated", "name": dup.name()})
                return

            if action == "import_image_layer":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                file_path = str(params.get("file_path") or "")
                name = str(params.get("layer_name") or "Imported Image")
                qimg = QImage(file_path)
                if qimg.isNull():
                    self._send_json(400, {"error": f"Failed to load image: {file_path}"})
                    return
                qimg = qimg.convertToFormat(QImage.Format.Format_ARGB32)
                node = doc.createNode(name, "paintlayer")
                bits = qimg.bits()
                bits.setsize(qimg.sizeInBytes())
                node.setPixelData(QByteArray(bits.asstring()), 0, 0, qimg.width(), qimg.height())
                doc.rootNode().addChildNode(node, None)
                doc.refreshProjection()
                self._send_json(200, {"status": "imported", "layer_name": name, "width": qimg.width(), "height": qimg.height()})
                return

            if action == "fill_layer":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                layer_name = str(params.get("layer_name") or "")
                node = _find_node(doc.rootNode(), layer_name) if layer_name else doc.activeNode()
                if node is None:
                    self._send_json(404, {"error": "Layer not found"})
                    return
                w, h = doc.width(), doc.height()
                qimg = QImage(w, h, QImage.Format.Format_ARGB32)
                qimg.fill(QColor(str(params.get("color_hex", "#FFFFFF"))))
                bits = qimg.bits()
                bits.setsize(qimg.sizeInBytes())
                node.setPixelData(QByteArray(bits.asstring()), 0, 0, w, h)
                doc.refreshProjection()
                self._send_json(200, {"status": "filled", "layer_name": node.name()})
                return

            if action == "pick_color":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                x, y = int(params.get("x", 0)), int(params.get("y", 0))
                raw = doc.pixelData(x, y, 1, 1)
                qimg = QImage(raw, 1, 1, QImage.Format.Format_ARGB32)
                c = qimg.pixelColor(0, 0)
                self._send_json(200, {"status": "ok", "x": x, "y": y, "hex": c.name(), "rgba": [c.red(), c.green(), c.blue(), c.alpha()]})
                return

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
                name = str(params.get("name", "Krita Canvas"))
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

            if action == "delete_layer":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                name = str(params.get("name") or "")
                node = _find_node(doc.rootNode(), name)
                if node is None:
                    self._send_json(404, {"error": f"Layer not found: {name}"})
                    return
                ok = node.remove()
                doc.refreshProjection()
                self._send_json(200, {"status": "deleted" if ok else "failed", "name": name})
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

            if action == "set_blending_mode":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                name = str(params.get("name") or "")
                mode = str(params.get("blending_mode") or "normal")
                node = _find_node(doc.rootNode(), name)
                if node is None:
                    self._send_json(404, {"error": f"Layer not found: {name}"})
                    return
                node.setBlendingMode(mode)
                doc.refreshProjection()
                self._send_json(200, {"status": "updated", "name": name, "blending_mode": mode})
                return

            if action == "add_mask":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                layer_name = str(params.get("layer_name") or "")
                mask_name = str(params.get("mask_name", "Mask"))
                mask_type = str(params.get("mask_type", "transparencymask"))
                parent = _find_node(doc.rootNode(), layer_name) if layer_name else doc.activeNode()
                if parent is None:
                    self._send_json(404, {"error": "Target layer not found"})
                    return
                if mask_type == "filtermask" and params.get("filter_name"):
                    flt = app.filter(str(params["filter_name"]))
                    mask = doc.createFilterMask(mask_name, flt, parent)
                else:
                    mask = doc.createTransparencyMask(mask_name)
                parent.addChildNode(mask, None)
                doc.refreshProjection()
                self._send_json(200, {"status": "added", "mask_name": mask_name, "mask_type": mask_type})
                return

            if action == "merge_down":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                name = str(params.get("name") or "")
                node = _find_node(doc.rootNode(), name) if name else doc.activeNode()
                if node is None:
                    self._send_json(404, {"error": "Layer not found"})
                    return
                merged = node.mergeDown()
                doc.refreshProjection()
                self._send_json(200, {"status": "merged", "result_layer": merged.name() if merged else ""})
                return

            if action == "flatten_image":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                doc.flatten()
                doc.refreshProjection()
                self._send_json(200, {"status": "flattened"})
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

            if action == "list_resources":
                rtype = str(params.get("resource_type", "gradient"))
                query = str(params.get("query") or "").lower()
                limit = int(params.get("limit", 30))
                res = app.resources(rtype)
                names = sorted(k for k in res.keys() if not query or query in k.lower())[:limit]
                self._send_json(200, {"status": "ok", "resource_type": rtype, "items": names})
                return

            if action == "list_filters":
                query = str(params.get("query") or "").lower()
                limit = int(params.get("limit", 50))
                names = sorted(f for f in app.filters() if not query or query in f.lower())[:limit]
                self._send_json(200, {"status": "ok", "filters": names})
                return

            if action == "list_actions":
                query = str(params.get("query") or "").lower()
                limit = int(params.get("limit", 50))
                names = sorted(a.objectName() for a in app.actions() if a.objectName() and (not query or query in a.objectName().lower()))[:limit]
                self._send_json(200, {"status": "ok", "actions": names})
                return

            if action == "trigger_action":
                act_name = str(params.get("action_name") or "")
                act = app.action(act_name)
                if act is None:
                    self._send_json(404, {"error": f"Action not found: {act_name}"})
                    return
                act.trigger()
                self._send_json(200, {"status": "triggered", "action_name": act_name})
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

            if action == "select_region":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                mode = str(params.get("mode", "rect"))
                if mode == "clear":
                    doc.setSelection(None)
                elif mode == "invert":
                    sel = doc.selection()
                    if sel is not None:
                        sel.invert()
                        doc.setSelection(sel)
                else:
                    sel = Selection()
                    x, y = int(params.get("x", 0)), int(params.get("y", 0))
                    w, h = int(params.get("width", 100)), int(params.get("height", 100))
                    if mode == "ellipse":
                        sel.selectElliptical(x, y, w, h)
                    else:
                        sel.select(x, y, w, h, 255)
                    doc.setSelection(sel)
                doc.refreshProjection()
                self._send_json(200, {"status": "updated", "mode": mode})
                return

            if action == "resize_canvas":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                w = int(params.get("width", doc.width()))
                h = int(params.get("height", doc.height()))
                xo = int(params.get("x_offset", 0))
                yo = int(params.get("y_offset", 0))
                doc.resizeImage(xo, yo, w, h)
                doc.refreshProjection()
                self._send_json(200, {"status": "resized", "width": w, "height": h})
                return

            if action == "crop":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                x, y = int(params.get("x", 0)), int(params.get("y", 0))
                w, h = int(params.get("width", doc.width())), int(params.get("height", doc.height()))
                doc.crop(x, y, w, h)
                doc.refreshProjection()
                self._send_json(200, {"status": "cropped", "width": w, "height": h})
                return

            if action == "transform_layer":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                name = str(params.get("name") or "")
                node = _find_node(doc.rootNode(), name) if name else doc.activeNode()
                if node is None:
                    self._send_json(404, {"error": "Layer not found"})
                    return
                dx, dy = int(params.get("dx", 0)), int(params.get("dy", 0))
                if dx or dy:
                    node.move(node.position().x() + dx, node.position().y() + dy)
                sx, sy = float(params.get("scale_x", 1.0)), float(params.get("scale_y", 1.0))
                if sx != 1.0 or sy != 1.0:
                    b = node.bounds()
                    node.scaleNode(QPointF(b.center().x(), b.center().y()), max(1, int(b.width() * sx)), max(1, int(b.height() * sy)), "Bicubic")
                deg = float(params.get("rotate_deg", 0.0))
                if deg != 0.0:
                    node.rotateNode(math.radians(deg))
                doc.refreshProjection()
                self._send_json(200, {"status": "transformed", "name": node.name()})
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

            if action == "set_animation_settings":
                if doc is None:
                    self._send_json(400, {"error": "No active document"})
                    return
                if params.get("fps") is not None:
                    doc.setFramesPerSecond(int(params["fps"]))
                if params.get("start_frame") is not None and params.get("end_frame") is not None:
                    doc.setFullClipRangeStartTime(int(params["start_frame"]))
                    doc.setFullClipRangeEndTime(int(params["end_frame"]))
                if params.get("current_frame") is not None:
                    doc.setCurrentTime(int(params["current_frame"]))
                if params.get("add_keyframe") and doc.activeNode() is not None:
                    doc.activeNode().enableAnimation()
                    doc.activeNode().setPinnedToTimeline(True)
                self._send_json(200, {"status": "updated", "fps": doc.framesPerSecond(), "current_frame": doc.currentTime()})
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


class KritaMCPBridgeExtension(Extension):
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
    Krita.instance().addExtension(KritaMCPBridgeExtension(Krita.instance()))
