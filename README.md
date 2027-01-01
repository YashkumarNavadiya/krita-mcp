# krita-mcp

[![Krita MCP server](https://mcprush.com/badge/krita-mcp/card.svg)](https://mcprush.com/to/krita-mcp?ref=badge)

[![PyPI](https://img.shields.io/pypi/v/krita-studio-mcp.svg)](https://pypi.org/project/krita-studio-mcp/) [![CI](https://github.com/YashkumarNavadiya/krita-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/YashkumarNavadiya/krita-mcp/actions/workflows/ci.yml) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE) [![MCP Registry](https://img.shields.io/badge/MCP_Registry-Published-38bdf8.svg)](https://registry.modelcontextprotocol.io/)

Model Context Protocol (MCP) server and live GUI bridge plugin for Krita

## Highlights

- **Zero runtime dependencies** — pure Python standard library (`urllib`, `json`, `subprocess`, `ssl`), minimal supply-chain footprint.
- **Token-efficient output** — compact structured JSON responses designed to conserve LLM context.
- **Dual transport** — `stdio` (default for desktop clients) and `--http` (Streamable HTTP on `127.0.0.1:8000/mcp`).

## Quickstart & Client Configuration

### Claude Desktop / Cursor / VS Code (`uvx`)

```json
{
  "mcpServers": {
    "krita": {
      "command": "uvx",
      "args": [
        "krita-studio-mcp"
      ],
      "env": {
        "KRITA_MCP_ALLOWED_ROOTS": "your-krita-mcp-allowed-roots"
      }
    }
  }
}
```

### CLI Usage (`pip` / `pipx`)

```bash
pip install krita-studio-mcp
krita-studio-mcp           # stdio (default)
krita-studio-mcp --http    # Streamable HTTP on 127.0.0.1:8000/mcp
```

## Tools (13)

| Tool | Description | Parameters |
|---|---|---|
| `krita_status` | Check Krita CLI, version, and live bridge health | `bridge_url` |
| `krita_file` | Document & headless file ops: create_kra, export, convert_batch, launch_gui, list_documents, get_info, new, open, save, close, set_active, export_active | `action`*, `params` |
| `krita_preview` | Get a compact base64 PNG canvas preview for visual inspection | `max_width` |
| `krita_layer` | Layer & mask ops: list, add, add_fill, add_clone, delete, duplicate, reorder, set_active, set_properties, set_blending, add_mask, merge_down, flatten, clear, export_all | `action`*, `params` |
| `krita_import` | Import/edit vector & raster layers: svg, text, image, list_shapes, edit_shape | `kind`*, `params` |
| `krita_draw` | Paint/draw ops: brush_stroke (real brush engine), stroke, shape, fill, gradient, pick_color | `action`*, `params` |
| `krita_brush` | Brushes, palettes & resources: list_brushes, set_brush, list_resources, get_palette, add_palette_color | `action`*, `params` |
| `krita_selection` | Selection ops: rect, ellipse, clear, invert | `mode`, `x`, `y`, `width`, `height` |
| `krita_transform` | Canvas, view & layer geometry: resize_canvas, crop, transform_layer, set_guides, set_color_space, set_view | `action`*, `params` |
| `krita_filter` | Filter ops: list, info, apply (e.g. gaussian blur, sharpen, invert) | `action`*, `params` |
| `krita_animation` | Animation timeline ops: set_settings, toggle_onion_skin, duplicate_frame, export | `action`*, `params` |
| `krita_action` | Krita menu actions & history: list, trigger, undo, redo | `action`*, `params` |
| `krita_batch` | Execute multiple bridge actions in a single MCP call to save turns and tokens | `steps`* |

*Parameters marked with `*` are required.*

## Environment Variables

| Variable | Required | Secret | Description |
|---|---|---|---|
| `KRITA_MCP_ALLOWED_ROOTS` | No | No | Configuration value for KRITA_MCP_ALLOWED_ROOTS |

## Security & License

- Scanned with `bandit` and tested with `pytest` on every commit via GitHub Actions CI.
- Dependabot vulnerability alerts and automated security updates enabled.
- **License:** MIT — see [LICENSE](LICENSE).

<!-- mcp-name: io.github.YashkumarNavadiya/krita-mcp -->
