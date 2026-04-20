# poe-assistant

Personal Path of Exile assistant for Claude Code. Analyzes YouTube build videos using transcripts and live game data through a local MCP server.

## Requisitos

- [Claude Code](https://claude.com/claude-code)
- [uv](https://docs.astral.sh/uv/) (gestor de dependencias Python)
- Python 3.11+

## Setup

```bash
git clone <repo> poe-assistant
cd poe-assistant
```

No hace falta instalar dependencias manualmente. El servidor MCP está definido en `.mcp.json` con `uv --directory mcp-poe-tools run server.py`, y `uv` crea el venv y resuelve `pyproject.toml` + `uv.lock` la primera vez que se ejecuta.

## Uso

Abre el proyecto con Claude Code:

```bash
claude
```

Claude Code detecta `.mcp.json` y pide aprobación para el servidor `poe-tools` la primera vez. Tras aprobar, verifica con:

```
/mcp
```

Debe aparecer `poe-tools` conectado.

## Tools disponibles (MCP `poe-tools`)

- `get_current_league` — liga de desafío activa en PoE 1.
- `download_transcript` — descarga transcripción de YouTube y extrae links de pobb.in de la descripción.
- `fetch_pob` — parsea un PoB (pobb.in, pastebin o código crudo) y devuelve build, skills, items, stats y config.
- `fetch_poe_build_meta` — agregados de poe.ninja: supports más usados, items, etc.
- `lookup_poe_gem` — datos exactos de una gem (niveles, mana cost, reservation).

## Flujo típico

1. Pegar URL de YouTube al chat.
2. Claude descarga el transcript y, si la descripción trae pobb.in, lo parsea automáticamente.
3. Analiza la build siguiendo la guía de `CLAUDE.md` (concepto central, skill + supports, auras, defensas, jewels, gear, ascendancy).

## Estructura

```
mcp-poe-tools/      servidor MCP (Python + uv)
transcripts/        transcripciones descargadas (gitignored)
CLAUDE.md           instrucciones para Claude Code
.mcp.json           definición del servidor MCP
```
