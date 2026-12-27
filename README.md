# krita-mcp

An open-source, **token-efficient Model Context Protocol (MCP)** server and **Krita Python plugin** for controlling [Krita](https://krita.org/) from AI assistants (Claude Desktop, Cursor, or custom MCP clients).

## Highlights
- **Token-Light Schema Design (13 Compact Tools covering 50+ Operations):** Groups all Krita capabilities into 13 clean action-dispatched tools (`~75%` fewer prompt tokens per turn compared to 50+ individual tool definitions) plus `krita_batch` to run multi-step macros in a single round-trip.
- **Zero-GUI Headless Mode:** Create native `.kra` files, export `.kra` to PNG/JPG/WEBP/PDF, and batch-convert files via Krita CLI (`QT_QPA_PLATFORM=offscreen`).
- **Live Krita GUI Bridge:** Control an open Krita session over localhost (`127.0.0.1:5731`) — documents, layers, masks, blending modes, SVG/text/image import, brushes, strokes/shapes/gradients, selections, transforms, filters, animation frames, onion skinning, undo/redo, and built-in Krita actions.

## Installation

```bash
pip install git+https://github.com/YashkumarNavadiya/krita-mcp.git
```

## Live Krita Plugin Setup (One-Command Auto-Install)

```bash
krita-mcp --install-plugin
```
Then restart Krita if it is already open.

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

## Tools (13 Compact Grouped Tools)
- `krita_status` — CLI version & live bridge health
- `krita_file` — `create_kra`, `export`, `convert_batch`, `launch_gui`, `list_documents`, `get_info`, `new`, `open`, `save`, `close`, `set_active`, `export_active`
- `krita_preview` — Compact base64 PNG canvas preview
- `krita_layer` — `list`, `add`, `add_fill`, `add_clone`, `delete`, `duplicate`, `reorder`, `set_active`, `set_properties`, `set_blending`, `add_mask` (`transparencymask`, `filtermask`, `transformmask`, `colorizemask`), `merge_down`, `flatten`, `clear`, `export_all`
- `krita_import` — `svg`, `text`, `image`, `list_shapes`, `edit_shape`
- `krita_draw` — `brush_stroke` (real Krita brush engine), `stroke`, `shape`, `fill`, `gradient`, `pick_color`
- `krita_brush` — `list_brushes`, `set_brush`, `list_resources`, `get_palette`, `add_palette_color`
- `krita_selection` — `rect`, `ellipse`, `clear`, `invert`
- `krita_transform` — `resize_canvas`, `crop`, `transform_layer`, `set_guides`, `set_color_space`, `set_view`
- `krita_filter` — `list`, `info`, `apply`
- `krita_animation` — `set_settings`, `toggle_onion_skin`, `duplicate_frame`, `export`
- `krita_action` — `list`, `trigger`, `undo`, `redo`
- `krita_batch` — Execute multiple bridge actions in a single call
