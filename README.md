# krita-mcp

An open-source **Model Context Protocol (MCP)** server and **Krita Python plugin** exposing **32 tools** for controlling [Krita](https://krita.org/) from AI assistants (Claude Desktop, Cursor, Antigravity, or custom agents).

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

## Available Tools (32)

### System & Documents
- `krita_status`, `krita_create_kra`, `krita_export`, `krita_list_documents`, `krita_new_document`, `krita_open_document`, `krita_save_document`, `krita_export_active`

### Layers, Masks, Blending & Vector Art
- `krita_list_layers`, `krita_add_layer`, `krita_delete_layer`, `krita_set_layer_properties`, `krita_set_blending_mode`, `krita_add_mask`, `krita_merge_down`, `krita_flatten_image`, `krita_add_svg_layer`

### Selections & Transforms
- `krita_select_region`, `krita_resize_canvas`, `krita_crop`, `krita_transform_layer`

### Brushes, Drawing, Resources, Actions, Filters & Animation
- `krita_list_brushes`, `krita_list_resources`, `krita_list_filters`, `krita_list_actions`, `krita_trigger_action`, `krita_set_brush`, `krita_draw_stroke`, `krita_draw_shape`, `krita_apply_filter`, `krita_set_animation_settings`, `krita_export_animation`
