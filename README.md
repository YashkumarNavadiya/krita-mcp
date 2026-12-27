# krita-mcp

An open-source **Model Context Protocol (MCP)** server and **Krita Python plugin** exposing **18 tools** for controlling [Krita](https://krita.org/) from AI assistants (Claude Desktop, Cursor, Antigravity, or custom agents).

## Features
- **Zero-GUI Headless Mode:** Create native `.kra` documents (`krita_create_kra`) and export `.kra` artwork to PNG/JPG/WEBP/PDF (`krita_export`) using Krita CLI (`QT_QPA_PLATFORM=offscreen`).
- **Full Live Krita GUI Bridge:** Control an open Krita session over localhost (`127.0.0.1:5731`) — manage documents, inspect/edit layers, import SVG vectors, switch brushes & colors, paint strokes/shapes, apply filters, and export animation frames.
- **Standard MCP `stdio` Transport:** Works out-of-the-box with any MCP-compliant client.

## Installation

```bash
pip install git+https://github.com/YashkumarNavadiya/krita-mcp.git
```

Or for local development:
```bash
git clone https://github.com/YashkumarNavadiya/krita-mcp.git
cd krita-mcp
pip install -e .
```

## MCP Client Configuration

```json
{
  "mcpServers": {
    "krita": {
      "command": "krita-mcp"
    }
  }
}
```

## Live Krita Plugin Setup (Required for Live Canvas/Layer Tools)

Copy the plugin into Krita's `pykrita` directory:
```bash
mkdir -p ~/.local/share/krita/pykrita
cp -r plugin/bingo_krita_bridge* ~/.local/share/krita/pykrita/
```
Then open Krita → **Settings → Configure Krita → Python Plugin Manager**, enable **BingoOS Krita MCP Bridge**, and restart Krita.

## Available Tools (18)

### System & Documents
- `krita_status` — Check Krita CLI version and live GUI bridge status.
- `krita_create_kra` — Create a `.kra` project archive headlessly.
- `krita_export` — Export `.kra` to PNG/JPG/WEBP/PDF headlessly.
- `krita_list_documents` — List open documents in Krita GUI.
- `krita_new_document` — Create a new canvas in Krita GUI.
- `krita_open_document` — Open an existing `.kra`, `.png`, or `.svg` file in Krita GUI.
- `krita_save_document` — Save the active document (or Save As).
- `krita_export_active` — Export the active GUI document to an image file.

### Layers & Vector Art
- `krita_list_layers` — Inspect the full layer tree (visibility, opacity, lock state).
- `krita_add_layer` — Add a `paintlayer`, `vectorlayer`, or `grouplayer`.
- `krita_set_layer_properties` — Toggle visibility, opacity (`0–255`), or lock state.
- `krita_add_svg_layer` — Import SVG vector markup directly as a Krita vector layer.

### Brushes, Drawing, Filters & Animation
- `krita_list_brushes` — Search Krita brush presets (`paintoppresets`).
- `krita_set_brush` — Set active brush preset, size, and `#RRGGBB` foreground color.
- `krita_draw_stroke` — Paint a polyline stroke onto a paint layer.
- `krita_draw_shape` — Draw a `rect`, `ellipse`, or `line` onto a paint layer.
- `krita_apply_filter` — Apply Krita filters (`gaussian blur`, `sharpen`, `invert`, etc.).
- `krita_export_animation` — Export animation frames from an animated Krita document.
