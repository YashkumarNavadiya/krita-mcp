# krita-mcp

[![CI](https://github.com/YashkumarNavadiya/krita-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/YashkumarNavadiya/krita-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)

An open-source, **token-efficient Model Context Protocol (MCP)** server and **Krita Python plugin** for controlling [Krita](https://krita.org/) from AI assistants (Claude Desktop, Cursor, VS Code, or custom MCP clients).

## Highlights
- **Token-Light Schema Design (13 Compact Tools covering 50+ Operations):** Groups all Krita capabilities into 13 clean action-dispatched tools (`~75%` fewer prompt tokens per turn compared to 50+ individual tool definitions) plus `krita_batch` to run multi-step macros in a single round-trip.
- **MCP Prompts & Resources:** Exposes `krita://capabilities` and workflow prompts via `prompts/list` & `prompts/get`.
- **Zero-GUI Headless Mode:** Create native `.kra` files, export `.kra` to PNG/JPG/WEBP/PDF, and batch-convert files via Krita CLI (`QT_QPA_PLATFORM=offscreen`).
- **Live Krita GUI Bridge:** Control an open Krita session over localhost (`127.0.0.1:5731`) — documents, layers, masks, blending modes, SVG/text/image import, brushes, strokes/shapes/gradients, selections, transforms, filters, animation frames, onion skinning, undo/redo, and built-in Krita actions.

## Prerequisites
- **Python 3.10+**
- **Krita 5.x** (optional for headless `.kra` ZIP generation; required for live GUI bridge & Krita CLI export)

## Installation & Quick Setup

### Option 1: Zero-Install with `uvx` (Recommended)
```json
{
  "mcpServers": {
    "krita": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/YashkumarNavadiya/krita-mcp.git",
        "krita-mcp"
      ]
    }
  }
}
```

### Option 2: Install with `pip`
```bash
pip install git+https://github.com/YashkumarNavadiya/krita-mcp.git
```

## Live Krita Plugin Setup (One-Command Auto-Install)

```bash
krita-mcp --install-plugin
```
Then restart Krita if it is already open.

## Client Configuration Locations
- **Claude Desktop (macOS):** `~/Library/Application Support/Claude/claude_desktop_config.json`
- **Claude Desktop (Windows):** `%APPDATA%\Claude\claude_desktop_config.json`
- **Claude Desktop (Linux):** `~/.config/Claude/claude_desktop_config.json`
- **Cursor / VS Code:** `.cursor/mcp.json` or `.vscode/mcp.json`

### Example with Environment Variables & Sandboxing
```json
{
  "mcpServers": {
    "krita": {
      "command": "krita-mcp",
      "env": {
        "KRITA_MCP_ALLOWED_ROOTS": "/path/to/artwork:/path/to/exports",
        "LOG_LEVEL": "INFO"
      }
    }
  }
}
```

## Environment Variables
| Variable | Description |
| :--- | :--- |
| `KRITA_MCP_ALLOWED_ROOTS` | Optional `:` (or `;` on Windows) separated list of allowed directories |
| `LOG_LEVEL` | Diagnostic logging to `stderr` (`DEBUG`, `INFO`, `WARNING`) |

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

## Example Prompts
- *"Create a 1080x1920 Krita document, add an Ink layer and a Color layer, draw a smooth brush stroke, and preview the canvas."*
- *"Export `~/Art/illustration.kra` to PNG and list all available Krita filters."*

## Troubleshooting
- If live bridge tools fail to connect, run `krita-mcp --install-plugin` and restart Krita.
- Logs go to `stderr` (`LOG_LEVEL=DEBUG` or `--log-level DEBUG`) so `stdout` stays strictly valid JSON-RPC.

## License
MIT — see [LICENSE](LICENSE).

---

*Independent community MCP server; not affiliated with KDE or the Krita Foundation.*

<!-- mcp-name: io.github.YashkumarNavadiya/krita-mcp -->
