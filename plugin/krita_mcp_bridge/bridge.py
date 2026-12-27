"""Krita MCP Bridge Plugin (runs inside Krita's embedded Python)."""

from __future__ import annotations

import base64
import json
import math
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from krita import Extension, Krita, ManagedColor, Palette, Selection, Swatch
from PyQt6.QtCore import QBuffer, QByteArray, QEvent, QIODevice, QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QApplication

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
        b = child.bounds()
        items.append(
            {
                "name": child.name(),
                "type": child.type(),
                "visible": bool(child.visible()),
                "opacity": int(child.opacity()),
                "locked": bool(child.locked()),
                "blending_mode": str(child.blendingMode()),
                "bounds": [b.x(), b.y(), b.width(), b.height()],
                "children": _serialize_nodes(child),
            }
        )
    return items


def _execute_action(app: Any, action: str, params: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    doc = app.activeDocument() if app else None

    if action == "batch":
        steps = params.get("steps") or []
        results = []
        for step in steps:
            if not isinstance(step, dict):
                continue
            sub_action = str(step.get("action") or "")
            sub_params = step.get("params") if isinstance(step.get("params"), dict) else {}
            code, payload = _execute_action(app, sub_action, sub_params)
            results.append({"action": sub_action, "code": code, "result": payload})
        return 200, {"status": "ok", "count": len(results), "results": results}

    if action == "list_documents":
        docs = [
            {"name": d.name(), "file_name": d.fileName(), "width": d.width(), "height": d.height(), "color_depth": d.colorDepth()}
            for d in app.documents()
        ]
        return 200, {"status": "ok", "documents": docs}

    if action == "set_active_document":
        name = str(params.get("name") or "")
        for d in app.documents():
            if d.name() == name or d.fileName() == name:
                app.setActiveDocument(d)
                return 200, {"status": "active", "name": d.name()}
        return 404, {"error": f"Document not found: {name}"}

    if action == "close_document":
        if doc is None:
            return 400, {"error": "No active document"}
        name = doc.name()
        ok = doc.close()
        return 200, {"status": "closed" if ok else "failed", "name": name}

    if action == "new_document":
        w = int(params.get("width", 1280))
        h = int(params.get("height", 720))
        name = str(params.get("name", "Krita Canvas"))
        res = float(params.get("resolution", 120.0))
        new_doc = app.createDocument(w, h, name, "RGBA", "U8", "", res)
        if app.activeWindow():
            app.activeWindow().addView(new_doc)
        return 200, {"status": "created", "name": name, "width": w, "height": h}

    if action == "open_document":
        file_path = str(params.get("file_path") or "")
        opened = app.openDocument(file_path)
        if opened and app.activeWindow():
            app.activeWindow().addView(opened)
        return 200, {"status": "opened" if opened else "failed", "file_path": file_path}

    if action == "save_document":
        if doc is None:
            return 400, {"error": "No active document"}
        out_path = str(params.get("file_path") or "")
        ok = doc.saveAs(out_path) if out_path else doc.save()
        return 200, {"status": "saved" if ok else "failed", "file_path": out_path or doc.fileName()}

    if action == "export_active":
        out_path = str(params.get("out_path") or "")
        if doc is None or not out_path:
            return 400, {"error": "activeDocument and out_path required"}
        doc.setBatchmode(True)
        ok = doc.exportImage(out_path, app.createInfoObject())
        return 200, {"status": "exported" if ok else "failed", "out_path": out_path}

    if action == "get_document_info":
        if doc is None:
            return 400, {"error": "No active document"}
        active_node = doc.activeNode()
        return 200, {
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
        }

    if action == "get_canvas_preview":
        if doc is None:
            return 400, {"error": "No active document"}
        max_w = max(64, int(params.get("max_width", 512)))
        w, h = doc.width(), doc.height()
        raw = doc.pixelData(0, 0, w, h)
        qimg = QImage(raw, w, h, QImage.Format.Format_ARGB32)
        if w > max_w:
            qimg = qimg.scaledToWidth(max_w)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        qimg.save(buf, "PNG")
        b64 = base64.b64encode(bytes(buf.data())).decode("ascii")
        return 200, {"status": "ok", "width": qimg.width(), "height": qimg.height(), "png_base64": b64}

    if action == "export_all_layers":
        if doc is None:
            return 400, {"error": "No active document"}
        out_dir = str(params.get("out_dir") or "")
        prefix = str(params.get("prefix") or "")
        if not out_dir:
            return 400, {"error": "out_dir required"}
        os.makedirs(out_dir, exist_ok=True)
        exported = []
        w, h = doc.width(), doc.height()
        for idx, child in enumerate(doc.rootNode().childNodes()):
            raw = child.pixelData(0, 0, w, h)
            qimg = QImage(raw, w, h, QImage.Format.Format_ARGB32)
            safe_name = "".join(c if c.isalnum() or c in "-_" else "_" for c in child.name())
            out_file = os.path.join(out_dir, f"{prefix}{idx:02d}_{safe_name}.png")
            qimg.save(out_file, "PNG")
            exported.append(out_file)
        return 200, {"status": "exported", "count": len(exported), "files": exported}

    if action == "list_layers":
        if doc is None:
            return 400, {"error": "No active document"}
        return 200, {"status": "ok", "layers": _serialize_nodes(doc.rootNode())}

    if action == "add_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name", "Layer"))
        ltype = str(params.get("layer_type", "paintlayer"))
        opacity = max(0, min(255, int(params.get("opacity", 255))))
        node = doc.createNode(name, ltype)
        node.setOpacity(opacity)
        doc.rootNode().addChildNode(node, None)
        doc.refreshProjection()
        return 200, {"status": "added", "name": name, "layer_type": ltype, "opacity": opacity}

    if action == "add_fill_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name", "Fill Layer"))
        gen_name = str(params.get("generator", "color"))
        info = app.createInfoObject()
        info.setProperty("color", QColor(str(params.get("color_hex", "#FAF8F2"))))
        node = doc.createFillLayer(name, gen_name, info, doc.selection() or Selection())
        doc.rootNode().addChildNode(node, None)
        doc.refreshProjection()
        return 200, {"status": "added", "name": name, "generator": gen_name}

    if action == "add_clone_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        src_name = str(params.get("source_name") or "")
        src = _find_node(doc.rootNode(), src_name) if src_name else doc.activeNode()
        if src is None:
            return 404, {"error": "Source layer not found"}
        name = str(params.get("name") or f"{src.name()} Clone")
        node = doc.createCloneLayer(name, src)
        doc.rootNode().addChildNode(node, None)
        doc.refreshProjection()
        return 200, {"status": "added", "name": name, "source": src.name()}

    if action == "delete_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name") or "")
        node = _find_node(doc.rootNode(), name)
        if node is None:
            return 404, {"error": f"Layer not found: {name}"}
        ok = node.remove()
        doc.refreshProjection()
        return 200, {"status": "deleted" if ok else "failed", "name": name}

    if action == "duplicate_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name") or "")
        node = _find_node(doc.rootNode(), name) if name else doc.activeNode()
        if node is None:
            return 404, {"error": "Layer not found"}
        dup = node.duplicate()
        if params.get("new_name"):
            dup.setName(str(params["new_name"]))
        doc.rootNode().addChildNode(dup, node)
        doc.refreshProjection()
        return 200, {"status": "duplicated", "name": dup.name()}

    if action == "reorder_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name") or "")
        direction = str(params.get("direction", "up")).lower()
        node = _find_node(doc.rootNode(), name) if name else doc.activeNode()
        if node is None:
            return 404, {"error": "Layer not found"}
        doc.setActiveNode(node)
        act = app.action("move_layer_up" if direction == "up" else "move_layer_down")
        if act:
            act.trigger()
        doc.refreshProjection()
        return 200, {"status": "reordered", "name": node.name(), "direction": direction}

    if action == "set_active_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name") or "")
        node = _find_node(doc.rootNode(), name)
        if node is None:
            return 404, {"error": f"Layer not found: {name}"}
        doc.setActiveNode(node)
        return 200, {"status": "active", "name": name}

    if action == "set_layer_properties":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name") or "")
        node = _find_node(doc.rootNode(), name)
        if node is None:
            return 404, {"error": f"Layer not found: {name}"}
        if params.get("visible") is not None:
            node.setVisible(bool(params["visible"]))
        if params.get("opacity") is not None:
            node.setOpacity(max(0, min(255, int(params["opacity"]))))
        if params.get("locked") is not None:
            node.setLocked(bool(params["locked"]))
        doc.refreshProjection()
        return 200, {"status": "updated", "name": name}

    if action == "set_blending_mode":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name") or "")
        mode = str(params.get("blending_mode") or "normal")
        node = _find_node(doc.rootNode(), name)
        if node is None:
            return 404, {"error": f"Layer not found: {name}"}
        node.setBlendingMode(mode)
        doc.refreshProjection()
        return 200, {"status": "updated", "name": name, "blending_mode": mode}

    if action == "add_mask":
        if doc is None:
            return 400, {"error": "No active document"}
        layer_name = str(params.get("layer_name") or "")
        mask_name = str(params.get("mask_name", "Mask"))
        mask_type = str(params.get("mask_type", "transparencymask"))
        parent = _find_node(doc.rootNode(), layer_name) if layer_name else doc.activeNode()
        if parent is None:
            return 404, {"error": "Target layer not found"}
        if mask_type == "filtermask" and params.get("filter_name"):
            mask = doc.createFilterMask(mask_name, app.filter(str(params["filter_name"])), parent)
        elif mask_type == "transformmask":
            mask = doc.createTransformMask(mask_name)
        elif mask_type == "colorizemask":
            mask = doc.createColorizeMask(mask_name)
        else:
            mask = doc.createTransparencyMask(mask_name)
        parent.addChildNode(mask, None)
        doc.refreshProjection()
        return 200, {"status": "added", "mask_name": mask_name, "mask_type": mask_type}

    if action == "merge_down":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name") or "")
        node = _find_node(doc.rootNode(), name) if name else doc.activeNode()
        if node is None:
            return 404, {"error": "Layer not found"}
        merged = node.mergeDown()
        doc.refreshProjection()
        return 200, {"status": "merged", "result_layer": merged.name() if merged else ""}

    if action == "flatten_image":
        if doc is None:
            return 400, {"error": "No active document"}
        doc.flatten()
        doc.refreshProjection()
        return 200, {"status": "flattened"}

    if action == "add_svg_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name", "SVG Layer"))
        svg_content = str(params.get("svg_content") or "")
        vlayer = doc.createVectorLayer(name)
        doc.rootNode().addChildNode(vlayer, None)
        shapes = vlayer.addShapesFromSvg(svg_content)
        doc.refreshProjection()
        return 200, {"status": "added", "name": name, "shapes_count": len(shapes)}

    if action == "list_vector_shapes":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("layer_name") or "")
        node = _find_node(doc.rootNode(), name) if name else doc.activeNode()
        if node is None or not hasattr(node, "shapes"):
            return 404, {"error": "Vector layer not found"}
        shapes = []
        for idx, sh in enumerate(node.shapes()):
            bb = sh.boundingBox()
            shapes.append({"index": idx, "name": sh.name(), "type": sh.type(), "bounds": [bb.x(), bb.y(), bb.width(), bb.height()]})
        return 200, {"status": "ok", "layer": node.name(), "shapes": shapes, "svg": node.toSvg()}

    if action == "edit_vector_shape":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("layer_name") or "")
        node = _find_node(doc.rootNode(), name) if name else doc.activeNode()
        if node is None or not hasattr(node, "shapes"):
            return 404, {"error": "Vector layer not found"}
        idx = int(params.get("shape_index", 0))
        shapes = node.shapes()
        if not (0 <= idx < len(shapes)):
            return 404, {"error": f"Shape index out of range: {idx}"}
        sh = shapes[idx]
        if params.get("remove"):
            sh.remove()
            doc.refreshProjection()
            return 200, {"status": "removed", "shape_index": idx}
        if params.get("dx") or params.get("dy"):
            pos = sh.position()
            sh.setPosition(QPointF(pos.x() + float(params.get("dx", 0)), pos.y() + float(params.get("dy", 0))))
        if params.get("z_index") is not None:
            sh.setZIndex(int(params["z_index"]))
        doc.refreshProjection()
        return 200, {"status": "updated", "shape_index": idx}

    if action == "add_text_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        text = _xml_escape(str(params.get("text") or "Text"))
        name = str(params.get("name") or "Text Layer")
        x, y = float(params.get("x", 100)), float(params.get("y", 100))
        size = int(params.get("font_size", 36))
        color = str(params.get("color_hex", "#1C2026"))
        family = _xml_escape(str(params.get("font_family", "Sans")))
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{doc.width()}" height="{doc.height()}">'
            f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" fill="{color}">{text}</text>'
            f"</svg>"
        )
        vlayer = doc.createVectorLayer(name)
        doc.rootNode().addChildNode(vlayer, None)
        shapes = vlayer.addShapesFromSvg(svg)
        doc.refreshProjection()
        return 200, {"status": "added", "name": name, "shapes_count": len(shapes)}

    if action == "import_image_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        file_path = str(params.get("file_path") or "")
        name = str(params.get("layer_name") or "Imported Image")
        qimg = QImage(file_path)
        if qimg.isNull():
            return 400, {"error": f"Failed to load image: {file_path}"}
        qimg = qimg.convertToFormat(QImage.Format.Format_ARGB32)
        node = doc.createNode(name, "paintlayer")
        bits = qimg.bits()
        bits.setsize(qimg.sizeInBytes())
        node.setPixelData(QByteArray(bits.asstring()), 0, 0, qimg.width(), qimg.height())
        doc.rootNode().addChildNode(node, None)
        doc.refreshProjection()
        return 200, {"status": "imported", "layer_name": name, "width": qimg.width(), "height": qimg.height()}

    if action == "list_brushes":
        query = str(params.get("query") or "").lower()
        limit = int(params.get("limit", 30))
        presets = app.resources("preset")
        names = sorted(k for k in presets.keys() if not query or query in k.lower())[:limit]
        return 200, {"status": "ok", "brushes": names}

    if action == "list_resources":
        rtype = str(params.get("resource_type", "gradient"))
        query = str(params.get("query") or "").lower()
        limit = int(params.get("limit", 30))
        res = app.resources(rtype)
        names = sorted(k for k in res.keys() if not query or query in k.lower())[:limit]
        return 200, {"status": "ok", "resource_type": rtype, "items": names}

    if action == "get_palette_colors":
        pal_name = str(params.get("palette_name") or "")
        palettes = app.resources("palette")
        res = palettes.get(pal_name)
        if res is None:
            return 404, {"error": f"Palette not found: {pal_name}"}
        pal = Palette(res)
        colors = []
        for row in range(pal.rows()):
            for col in range(pal.columnCount()):
                sw = pal.colorSetEntryByIndex(row * pal.columnCount() + col)
                if sw.isValid():
                    qc = sw.color().colorForCanvas(None)
                    colors.append({"name": sw.name(), "hex": qc.name()})
        return 200, {"status": "ok", "palette_name": pal_name, "colors": colors}

    if action == "add_palette_color":
        pal_name = str(params.get("palette_name") or "")
        palettes = app.resources("palette")
        res = palettes.get(pal_name)
        if res is None:
            return 404, {"error": f"Palette not found: {pal_name}"}
        pal = Palette(res)
        qc = QColor(str(params.get("color_hex", "#38BDF8")))
        mc = ManagedColor.fromQColor(qc)
        sw = Swatch(mc)
        sw.setName(str(params.get("color_name") or qc.name()))
        pal.addEntry(sw)
        pal.save()
        return 200, {"status": "added", "palette_name": pal_name, "color_hex": qc.name()}

    if action == "list_filters":
        query = str(params.get("query") or "").lower()
        limit = int(params.get("limit", 50))
        names = sorted(f for f in app.filters() if not query or query in f.lower())[:limit]
        return 200, {"status": "ok", "filters": names}

    if action == "get_filter_info":
        filter_name = str(params.get("filter_name") or "")
        flt = app.filter(filter_name)
        if flt is None:
            return 404, {"error": f"Filter not found: {filter_name}"}
        props = flt.configuration().properties()
        return 200, {"status": "ok", "filter_name": filter_name, "properties": {str(k): str(v) for k, v in props.items()}}

    if action == "list_actions":
        query = str(params.get("query") or "").lower()
        limit = int(params.get("limit", 50))
        names = sorted(a.objectName() for a in app.actions() if a.objectName() and (not query or query in a.objectName().lower()))[:limit]
        return 200, {"status": "ok", "actions": names}

    if action == "trigger_action":
        act_name = str(params.get("action_name") or "")
        act = app.action(act_name)
        if act is None:
            return 404, {"error": f"Action not found: {act_name}"}
        act.trigger()
        return 200, {"status": "triggered", "action_name": act_name}

    if action == "set_brush":
        view = app.activeWindow().activeView() if app.activeWindow() else None
        if view is None:
            return 400, {"error": "No active view"}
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
        return 200, {"status": "updated", "preset_name": preset_name}

    if action == "brush_stroke":
        win = app.activeWindow()
        qwin = win.qwindow() if win else None
        pts = params.get("points") or []
        if qwin is None or len(pts) < 2:
            return 400, {"error": "Active Krita window and >=2 points required"}
        widget = qwin.focusWidget() or qwin
        for idx, pt in enumerate(pts):
            qp = QPointF(float(pt[0]), float(pt[1]))
            ev_type = QEvent.Type.MouseButtonPress if idx == 0 else (QEvent.Type.MouseButtonRelease if idx == len(pts) - 1 else QEvent.Type.MouseMove)
            btn = Qt.MouseButton.LeftButton if idx in (0, len(pts) - 1) else Qt.MouseButton.NoButton
            ev = QMouseEvent(ev_type, qp, qp, btn, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(widget, ev)
        if doc:
            doc.refreshProjection()
        return 200, {"status": "painted", "points": len(pts)}

    if action in {"draw_stroke", "draw_shape"}:
        if doc is None:
            return 400, {"error": "No active document"}
        layer_name = str(params.get("layer_name") or "")
        node = _find_node(doc.rootNode(), layer_name) if layer_name else doc.activeNode()
        if node is None:
            return 404, {"error": "Target paint layer not found"}
        w, h = doc.width(), doc.height()
        raw_bytes = node.pixelData(0, 0, w, h)
        qimg = QImage(raw_bytes, w, h, QImage.Format.Format_ARGB32)
        painter = QPainter(qimg)
        color = QColor(str(params.get("color_hex", "#1C2026")))
        painter.setPen(QPen(color, float(params.get("stroke_width", 4.0))))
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
        return 200, {"status": "drawn", "action": action}

    if action == "fill_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        layer_name = str(params.get("layer_name") or "")
        node = _find_node(doc.rootNode(), layer_name) if layer_name else doc.activeNode()
        if node is None:
            return 404, {"error": "Layer not found"}
        w, h = doc.width(), doc.height()
        qimg = QImage(w, h, QImage.Format.Format_ARGB32)
        qimg.fill(QColor(str(params.get("color_hex", "#FFFFFF"))))
        bits = qimg.bits()
        bits.setsize(qimg.sizeInBytes())
        node.setPixelData(QByteArray(bits.asstring()), 0, 0, w, h)
        doc.refreshProjection()
        return 200, {"status": "filled", "layer_name": node.name()}

    if action == "draw_gradient":
        if doc is None:
            return 400, {"error": "No active document"}
        layer_name = str(params.get("layer_name") or "")
        node = _find_node(doc.rootNode(), layer_name) if layer_name else doc.activeNode()
        if node is None:
            return 404, {"error": "Target paint layer not found"}
        w, h = doc.width(), doc.height()
        qimg = QImage(w, h, QImage.Format.Format_ARGB32)
        painter = QPainter(qimg)
        grad = QLinearGradient(
            float(params.get("x1", 0)), float(params.get("y1", 0)),
            float(params.get("x2", w)), float(params.get("y2", h)),
        )
        grad.setColorAt(0.0, QColor(str(params.get("start_hex", "#070B12"))))
        grad.setColorAt(1.0, QColor(str(params.get("end_hex", "#38BDF8"))))
        painter.fillRect(0, 0, w, h, grad)
        painter.end()
        bits = qimg.bits()
        bits.setsize(qimg.sizeInBytes())
        node.setPixelData(QByteArray(bits.asstring()), 0, 0, w, h)
        doc.refreshProjection()
        return 200, {"status": "drawn", "layer_name": node.name()}

    if action == "clear_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        layer_name = str(params.get("layer_name") or "")
        node = _find_node(doc.rootNode(), layer_name) if layer_name else doc.activeNode()
        if node is None:
            return 404, {"error": "Layer not found"}
        w, h = doc.width(), doc.height()
        qimg = QImage(w, h, QImage.Format.Format_ARGB32)
        qimg.fill(QColor(0, 0, 0, 0))
        bits = qimg.bits()
        bits.setsize(qimg.sizeInBytes())
        node.setPixelData(QByteArray(bits.asstring()), 0, 0, w, h)
        doc.refreshProjection()
        return 200, {"status": "cleared", "layer_name": node.name()}

    if action == "pick_color":
        if doc is None:
            return 400, {"error": "No active document"}
        x, y = int(params.get("x", 0)), int(params.get("y", 0))
        raw = doc.pixelData(x, y, 1, 1)
        qimg = QImage(raw, 1, 1, QImage.Format.Format_ARGB32)
        c = qimg.pixelColor(0, 0)
        return 200, {"status": "ok", "x": x, "y": y, "hex": c.name(), "rgba": [c.red(), c.green(), c.blue(), c.alpha()]}

    if action == "select_region":
        if doc is None:
            return 400, {"error": "No active document"}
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
        return 200, {"status": "updated", "mode": mode}

    if action == "resize_canvas":
        if doc is None:
            return 400, {"error": "No active document"}
        w = int(params.get("width", doc.width()))
        h = int(params.get("height", doc.height()))
        doc.resizeImage(int(params.get("x_offset", 0)), int(params.get("y_offset", 0)), w, h)
        doc.refreshProjection()
        return 200, {"status": "resized", "width": w, "height": h}

    if action == "crop":
        if doc is None:
            return 400, {"error": "No active document"}
        w, h = int(params.get("width", doc.width())), int(params.get("height", doc.height()))
        doc.crop(int(params.get("x", 0)), int(params.get("y", 0)), w, h)
        doc.refreshProjection()
        return 200, {"status": "cropped", "width": w, "height": h}

    if action == "transform_layer":
        if doc is None:
            return 400, {"error": "No active document"}
        name = str(params.get("name") or "")
        node = _find_node(doc.rootNode(), name) if name else doc.activeNode()
        if node is None:
            return 404, {"error": "Layer not found"}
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
        return 200, {"status": "transformed", "name": node.name()}

    if action == "set_guides":
        if doc is None:
            return 400, {"error": "No active document"}
        doc.setHorizontalGuides([float(y) for y in (params.get("y_guides") or [])])
        doc.setVerticalGuides([float(x) for x in (params.get("x_guides") or [])])
        doc.setGuidesVisible(bool(params.get("visible", True)))
        doc.setGuidesLocked(bool(params.get("lock", False)))
        return 200, {"status": "updated"}

    if action == "set_color_space":
        if doc is None:
            return 400, {"error": "No active document"}
        model = str(params.get("color_model", "RGBA"))
        depth = str(params.get("color_depth", "U8"))
        ok = doc.setColorSpace(model, depth, str(params.get("profile", "")))
        doc.refreshProjection()
        return 200, {"status": "updated" if ok else "failed", "color_model": model, "color_depth": depth}

    if action == "set_view":
        view = app.activeWindow().activeView() if app.activeWindow() else None
        canvas = view.canvas() if view else None
        if canvas is None:
            return 400, {"error": "No active canvas view"}
        if params.get("zoom_level") is not None:
            canvas.setZoomLevel(float(params["zoom_level"]))
        if params.get("rotation_deg") is not None:
            canvas.setRotation(float(params["rotation_deg"]))
        return 200, {"status": "updated"}

    if action in {"undo", "redo"}:
        act_name = "edit_undo" if action == "undo" else "edit_redo"
        act = app.action(act_name)
        steps = max(1, min(50, int(params.get("steps", 1))))
        if act is None:
            return 404, {"error": f"Action not found: {act_name}"}
        for _ in range(steps):
            act.trigger()
        return 200, {"status": "triggered", "action": action, "steps": steps}

    if action == "toggle_onion_skin":
        act = app.action("toggle_onion_skin")
        if act is None:
            return 404, {"error": "toggle_onion_skin action not available"}
        act.trigger()
        return 200, {"status": "toggled"}

    if action == "duplicate_frame":
        if doc is None:
            return 400, {"error": "No active document"}
        src = int(params.get("src_frame", 0))
        dst = int(params.get("dst_frame", src + 1))
        doc.setCurrentTime(src)
        node = doc.activeNode()
        if node is not None:
            node.enableAnimation()
        doc.setCurrentTime(dst)
        return 200, {"status": "updated", "src_frame": src, "dst_frame": dst}

    if action == "apply_filter":
        if doc is None:
            return 400, {"error": "No active document"}
        filter_name = str(params.get("filter_name") or "")
        flt = app.filter(filter_name)
        if flt is None:
            return 404, {"error": f"Filter not found: {filter_name}"}
        cfg = flt.configuration()
        for k, v in (params.get("config") or {}).items():
            cfg.setProperty(k, v)
        flt.setConfiguration(cfg)
        ok = flt.apply(doc.activeNode(), 0, 0, doc.width(), doc.height())
        doc.refreshProjection()
        return 200, {"status": "applied" if ok else "failed", "filter_name": filter_name}

    if action == "set_animation_settings":
        if doc is None:
            return 400, {"error": "No active document"}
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
        return 200, {"status": "updated", "fps": doc.framesPerSecond(), "current_frame": doc.currentTime()}

    if action == "export_animation":
        if doc is None:
            return 400, {"error": "No active document"}
        out_dir = str(params.get("out_dir") or "")
        start_f = int(params.get("start_frame", 0))
        end_f = int(params.get("end_frame", doc.fullClipRangeEndTime()))
        doc.setBatchmode(True)
        ok = doc.exportImage(f"{out_dir}/frame_.png", app.createInfoObject())
        return 200, {"status": "exported" if ok else "failed", "out_dir": out_dir, "start_frame": start_f, "end_frame": end_f}

    return 400, {"error": f"Unknown action: {action}"}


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
        try:
            code, payload = _execute_action(Krita.instance(), action, params)
            self._send_json(code, payload)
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
