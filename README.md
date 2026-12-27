# krita-mcp

An open-source **Model Context Protocol (MCP)** server and optional **Krita Python plugin** for controlling [Krita](https://krita.org/) from AI assistants (Claude Desktop, Cursor, Antigravity, or custom agents).

## Features
- **Zero-GUI Headless Mode:** Create native `.kra` documents (`krita_create_kra`) and export `.kra` artwork to PNG/JPG/etc. (`krita_export`) using Krita's CLI with `QT_QPA_PLATFORM=offscreen`.
- **Live Krita GUI Bridge:** Optional `pykrita` plugin exposing a localhost-only bridge (`127.0.0.1:5731`) for creating canvases, listing open documents, and exporting active artwork directly inside a running Krita session (`krita_live_command`).
- **Standard MCP `stdio` Transport:** Compatible with any MCP-compliant client.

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

Add `krita-mcp` to your MCP client config (Claude Desktop, Cursor, etc.):
```json
{
  "mcpServers": {
    "krita": {
      "command": "krita-mcp"
    }
  }
}
```

## Live Krita Plugin Setup (Optional)

Copy the plugin into Krita's `pykrita` directory:
```bash
mkdir -p ~/.local/share/krita/pykrita
cp -r plugin/bingo_krita_bridge* ~/.local/share/krita/pykrita/
```
Then open Krita → **Settings → Configure Krita → Python Plugin Manager**, enable **BingoOS Krita MCP Bridge**, and restart Krita.

## Tools
- `krita_status` — Check installed Krita version and live bridge status.
- `krita_create_kra` — Create a `.kra` project archive.
- `krita_export` — Export `.kra` to PNG/JPG/etc. headlessly.
- `krita_live_command` — Send `list_documents`, `new_document`, or `export_active` to an open Krita GUI.
