# krita-mcp

An open-source **Model Context Protocol (MCP)** server and **Krita Python plugin** exposing **51 tools** for controlling [Krita](https://krita.org/) from AI assistants (Claude Desktop, Cursor, or custom MCP clients).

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

## Live Krita Plugin Setup (One-Command Auto-Install)

Run the built-in installer to copy **Krita MCP Bridge** into Krita's `pykrita` directory and enable it automatically in `kritarc`:
```bash
krita-mcp --install-plugin
```
Then restart Krita if it is already open.

*(Manual fallback: copy `plugin/krita_mcp_bridge*` into `~/.local/share/krita/pykrita/` and enable **Krita MCP Bridge** in **Settings → Configure Krita → Python Plugin Manager**.)*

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

## Available Tools (51)

### System & Documents
- `krita_status`, `krita_create_kra`, `krita_export`, `krita_convert_batch`, `krita_list_documents`, `krita_get_document_info`, `krita_get_canvas_preview`, `krita_new_document`, `krita_open_document`, `krita_save_document`, `krita_export_active`, `krita_export_all_layers`, `krita_set_guides`, `krita_set_color_space`, `krita_undo`, `krita_redo`

### Layers, Masks, Blending, Import & Color
- `krita_list_layers`, `krita_add_layer`, `krita_delete_layer`, `krita_duplicate_layer`, `krita_reorder_layer`, `krita_set_active_layer`, `krita_set_layer_properties`, `krita_set_blending_mode`, `krita_add_mask`, `krita_merge_down`, `krita_flatten_image`, `krita_add_svg_layer`, `krita_add_text_layer`, `krita_import_image_layer`, `krita_fill_layer`, `krita_draw_gradient`, `krita_clear_layer`, `krita_pick_color`

### Selections & Transforms
- `krita_select_region`, `krita_resize_canvas`, `krita_crop`, `krita_transform_layer`

### Brushes, Drawing, Resources, Actions, Filters & Animation
- `krita_list_brushes`, `krita_list_resources`, `krita_list_filters`, `krita_list_actions`, `krita_trigger_action`, `krita_set_brush`, `krita_draw_stroke`, `krita_draw_shape`, `krita_apply_filter`, `krita_set_animation_settings`, `krita_toggle_onion_skin`, `krita_duplicate_frame`, `krita_export_animation`
