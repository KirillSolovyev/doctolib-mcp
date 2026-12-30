# doctolib-mcp

A small, local MCP server for finding appointments on [doctolib.fr](https://www.doctolib.fr).
It finds practitioners, reads visit types and public fees, checks free slots, and returns a Doctolib booking link.

The server never signs in, holds a slot, books, or cancels. You finish the booking on Doctolib.

This project is not affiliated with Doctolib. It uses endpoints from Doctolib's patient website, which are not a
public API and may change. Doctolib's terms prohibit automated collection without its consent, so use this only for
occasional personal searches.

## Tools

| Tool | Use |
|---|---|
| `suggest_keywords` | Find Doctolib speciality, procedure, or practitioner names. |
| `find_practitioner` | Find a practitioner or clinic by name. |
| `search_practitioners` | Search near a French postcode or town. |
| `practitioner_profile` | Read visit types, restrictions, public fees, payment methods, and opening hours. |
| `availability` | List free slots for exact Paris calendar days, including substitute practitioners. |
| `get_booking_url` | Open Doctolib with the practice and visit motive preselected. |

Doctolib does not expose sick-leave policy, CPAM transmission, reimbursement-form handling, or required consents
through these endpoints. Check those on Doctolib before booking.

Requests to Doctolib are serialized and spaced at least one second apart. Town and postcode lookups use
[geo.api.gouv.fr](https://geo.api.gouv.fr).

## Install

Install [uv](https://docs.astral.sh/uv/), clone this repository, then run:

```sh
cd /absolute/path/to/doctolib-mcp
uv sync
```

The server command is:

```sh
/absolute/path/to/doctolib-mcp/.venv/bin/doctolib-mcp
```

Use this absolute path in the app configurations below.

## Add to Codex

Add this to `~/.codex/config.toml`:

```toml
[mcp_servers.doctolib]
command = "/absolute/path/to/doctolib-mcp/.venv/bin/doctolib-mcp"
```

Restart Codex after changing the config.

## Add to Claude Code

Run:

```sh
claude mcp add --scope user doctolib -- /absolute/path/to/doctolib-mcp/.venv/bin/doctolib-mcp
claude mcp get doctolib
```

Start a new Claude Code session after adding the server.

## Add to Mistral Vibe

Vibe Desktop loads local MCP servers through plugins. Create a plugin folder:

```sh
mkdir -p ~/.vibe/plugins/doctolib/bin
```

Create `~/.vibe/plugins/doctolib/plugin.json`:

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
  "name": "doctolib",
  "version": "0.1.0",
  "description": "Search Doctolib practitioners and appointment availability.",
  "license": "MIT",
  "extensions": {
    "ai.mistral.vibe": {
      "schemaVersion": 1,
      "toolNamespace": "doctolib"
    }
  }
}
```

Create `~/.vibe/plugins/doctolib/mcp.json`:

```json
{
  "$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
  "mcpServers": {
    "doctolib": {
      "type": "stdio",
      "command": "./bin/doctolib-mcp",
      "args": []
    }
  }
}
```

Create `~/.vibe/plugins/doctolib/bin/doctolib-mcp`, replacing the path with your checkout:

```sh
#!/bin/sh
exec /absolute/path/to/doctolib-mcp/.venv/bin/doctolib-mcp "$@"
```

Make it executable:

```sh
chmod 755 ~/.vibe/plugins/doctolib/bin/doctolib-mcp
```

Restart Vibe Desktop, then open **Plugins → Installed** and turn on **doctolib** if it is off. Start a new chat after
enabling it. In Vibe CLI, run `/reload` or start a new session.

Do not also add Doctolib under `[[mcp_servers]]` in `~/.vibe/config.toml`; the plugin is enough.

## Test

```sh
uv run pytest
uv run ruff check .
```
