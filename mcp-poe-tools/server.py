"""MCP server exposing PoE data tools and YouTube transcript download."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

# Ensure local modules are importable
sys.path.insert(0, str(Path(__file__).parent))

import poe_leagues  # noqa: E402
import poe_ninja_builds  # noqa: E402
import poewiki  # noqa: E402
from youtube import fetch_video, TranscriptUnavailableError  # noqa: E402

mcp = FastMCP("poe-tools")

TRANSCRIPTS_DIR = Path(__file__).parent.parent / "transcripts"
TRANSCRIPTS_DIR.mkdir(exist_ok=True)


# ── YouTube transcript ──────────────────────────────────────────────


@mcp.tool()
def download_transcript(
    url: str, languages: list[str] | None = None
) -> str:
    """Download a YouTube video transcript and save it locally.

    Args:
        url: YouTube video URL
        languages: Preferred languages (default: ["en", "es"])

    Returns:
        Path to saved transcript file + video metadata summary.
    """
    langs = languages or ["en", "es"]
    try:
        result = fetch_video(url, langs)
    except TranscriptUnavailableError as exc:
        return f"Error: {exc}"
    except ValueError as exc:
        return f"Error: {exc}"

    filename = f"{result.metadata.youtube_id}.md"
    filepath = TRANSCRIPTS_DIR / filename

    header = (
        f"# {result.metadata.title}\n"
        f"**Channel:** {result.metadata.channel}\n"
        f"**Date:** {result.metadata.upload_date}\n"
        f"**Duration:** {result.metadata.duration_s}s\n"
        f"**Language:** {result.language}\n"
        f"**URL:** {result.metadata.url}\n\n"
        f"---\n\n"
    )
    filepath.write_text(header + result.formatted, encoding="utf-8")

    return (
        f"Transcript saved to: {filepath}\n"
        f"Title: {result.metadata.title}\n"
        f"Channel: {result.metadata.channel}\n"
        f"Duration: {result.metadata.duration_s}s\n"
        f"Language: {result.language}\n\n"
        f"Use Read tool to read the file content."
    )


# ── PoE build meta (poe.ninja) ──────────────────────────────────────


@mcp.tool()
def fetch_poe_build_meta(
    class_name: str | None = None,
    skill: str | None = None,
    item: str | None = None,
    top_n: int = 5,
) -> str:
    """Query real Path of Exile build usage data from poe.ninja.

    Returns top skills, supports, keystones, items, etc. from the
    current challenge league softcore ladder.

    CALL THIS whenever discussing: gems, links, skill setups, support
    gems, items, uniques, passives, keystones, pantheon, anointments,
    masteries, atlas skills, bandits, or build viability/popularity.

    Args:
        class_name: Ascendancy class filter (e.g. "Hierophant", "Assassin")
        skill: Main skill filter (e.g. "Spark", "Viper Strike of the Mamba")
        item: Item filter (e.g. "Rain of Splinters")
        top_n: Entries per category (1-15, default 5)
    """
    top_n = max(1, min(15, top_n))
    league_url = poe_ninja_builds.current_challenge_league_url()
    result = poe_ninja_builds.fetch_build_search(
        league_url=league_url,
        type_="exp",
        class_=class_name,
        skills=skill,
        items=item,
    )

    categories: list[dict] = []
    for cat in result.categories:
        if not cat.entries:
            continue
        top = cat.entries[:top_n]
        categories.append({
            "name": cat.plural,
            "entries": [
                {
                    "name": entry.name,
                    "pct": round(100 * entry.count / result.total_characters, 1)
                    if result.total_characters else 0.0,
                    "count": entry.count,
                }
                for entry in top
            ],
        })

    summary = {
        "league": result.league_url,
        "type": result.type,
        "total_characters": result.total_characters,
        "filters": {
            k: v for k, v in {
                "class_name": class_name,
                "skill": skill,
                "item": item,
            }.items() if v
        },
        "categories": categories,
    }
    return json.dumps(summary, ensure_ascii=False)


# ── Gem lookup (poewiki) ─────────────────────────────────────────────


@mcp.tool()
def lookup_poe_gem(name: str, level: int | None = None) -> str:
    """Look up exact gem stats from poewiki.net (community wiki).

    Returns the gem level progression table with canonical column
    headers: ManaReservation (auras), Mana Cost (cast skills),
    Required Level, damage ranges, radius, etc.

    Call this multiple times in a single response when calculating
    mana reservation or comparing gems. NEVER say "I need more data"
    when this tool can provide it.

    Args:
        name: Canonical gem name (e.g. "Fireball", "Melee Physical Damage Support")
        level: Optional specific gem level to query
    """
    try:
        payload = poewiki.fetch_gem(name, level=level)
    except poewiki.WikiLookupError as exc:
        return json.dumps({
            "found": False,
            "queried": name,
            "error": str(exc),
            "hint": "Try exact canonical name. Include ' Support' for support gems.",
        }, ensure_ascii=False)
    return json.dumps({"found": True, **payload}, ensure_ascii=False)


# ── Leagues ──────────────────────────────────────────────────────────


@mcp.tool()
def get_current_league() -> str:
    """Get the current PoE 1 challenge league name.

    Returns only the active challenge league (e.g. "Mirage").
    This is the league all build videos and meta data refer to.
    """
    leagues = poe_leagues.get_poe1_leagues()
    # First non-permanent league is the active challenge
    challenge = [l for l in leagues if l not in ("Standard", "Hardcore")]
    return challenge[0] if challenge else "Standard"


# ── Entry point ──────────────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()
