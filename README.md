# doctolib-mcp

A small, local MCP server for finding appointments on [doctolib.fr](https://www.doctolib.fr).
It finds practitioners, reads visit types and public fees, checks free slots, and returns a Doctolib booking link.

The server never signs in, holds a slot, books, or cancels. You finish the booking on Doctolib.

**Not affiliated with Doctolib.** It uses the JSON endpoints behind Doctolib's website, which are not a public API and can
change or break at any time. Scraping is against Doctolib's
[terms of use](https://doctolib.legal/CU-B2C-FR) (CGU, article 12.1). Use it at your own risk.

## Tools

| Tool | Use |
|---|---|
| `suggest_keywords` | Find Doctolib speciality, procedure, or practitioner names. |
| `find_practitioner` | Find a practitioner or clinic by name. |
| `search_practitioners` | Search near a French postcode or town. |
| `practitioner_profile` | Read visit types, restrictions, public fees, payment methods, and opening hours. |
| `availability` | List free slots for exact Paris calendar days, including substitute practitioners. |
| `get_booking_url` | Open Doctolib with the practice and visit motive preselected. |

The Vibe plugin includes a `doctolib` skill. It asks whether the patient has Carte Vitale or French health insurance
coverage and a mutuelle before searching, then uses the MCP tools for search and the browser only for booking steps
that the MCP server does not cover.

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

This repository is also a Vibe plugin. Install [uv](https://docs.astral.sh/uv/), then clone it into Vibe's user
plugin folder:

```sh
mkdir -p ~/.vibe/plugins
git clone https://github.com/KirillSolovyev/doctolib-mcp.git ~/.vibe/plugins/doctolib
```

Restart Vibe Desktop. If **doctolib** is off, open **Plugins → Installed** and turn it on, then start a new chat. In
Vibe CLI, run `/reload-plugins` or start a new session.

The first launch can take a few seconds while `uv` installs the Python dependencies in Vibe's plugin data folder.

To update the plugin:

```sh
git -C ~/.vibe/plugins/doctolib pull
```

Restart Vibe Desktop or run `/reload-plugins` after updating.

Do not also add Doctolib under `[[mcp_servers]]` in `~/.vibe/config.toml`; the plugin is enough.

## Test

```sh
uv run pytest
uv run ruff check .
```
