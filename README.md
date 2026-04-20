# poe-assistant

Personal Path of Exile assistant for Claude Code. Analyzes YouTube build videos using transcripts and live game data through a local MCP server.

## Requirements

- [Claude Code](https://claude.com/claude-code)
- [uv](https://docs.astral.sh/uv/) (Python dependency manager)
- Python 3.11+

## Setup

```bash
git clone <repo> poe-assistant
cd poe-assistant
```

No need to install dependencies manually. The MCP server is defined in `.mcp.json` with `uv --directory mcp-poe-tools run server.py`, and `uv` creates the venv and resolves `pyproject.toml` + `uv.lock` on first run.

## Usage

Open the project with Claude Code:

```bash
claude
```

Claude Code detects `.mcp.json` and prompts for approval of the `poe-tools` server the first time. After approving, verify with:

```
/mcp
```

`poe-tools` should appear as connected.

## Available tools (MCP `poe-tools`)

- `get_current_league` — active challenge league in PoE 1.
- `download_transcript` — downloads a YouTube transcript and extracts pobb.in links from the description.
- `fetch_pob` — parses a PoB (pobb.in, pastebin, or raw code) and returns build, skills, items, stats, and config.
- `fetch_poe_build_meta` — poe.ninja aggregates: most-used supports, items, etc.
- `lookup_poe_gem` — exact gem data (levels, mana cost, reservation).

## Typical flow

1. Paste a YouTube URL into the chat.
2. Claude downloads the transcript and, if the description contains a pobb.in link, parses it automatically.
3. Analyzes the build following the guide in `CLAUDE.md` (core concept, main skill + supports, auras, defenses, jewels, gear, ascendancy).

## Structure

```
mcp-poe-tools/      MCP server (Python + uv)
transcripts/        downloaded transcripts (gitignored)
CLAUDE.md           instructions for Claude Code
.mcp.json           MCP server definition
```
