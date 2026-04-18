"""Scraper of the community PoE wiki (poewiki.net).

We pull the "Gem level progression" table that every active-skill /
support-gem / aura page publishes. It is the canonical source the
community maintains for gem numbers and stays current with the live
patch — unlike RePoE's fork which trails the game by several leagues.

Only one scraper function lives here for now. The parser is generic
enough to handle any gem page because it keeps the column headers
verbatim instead of forcing a schema.
"""

from __future__ import annotations

import html as html_std
import logging
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

logger = logging.getLogger(__name__)

_BASE = "https://www.poewiki.net/wiki/"
_USER_AGENT = "poe-yt-transcript/0.1 (personal use; research only)"
_TIMEOUT = 20.0
_CACHE_TTL = 7 * 24 * 3600.0  # 7 days

_CACHE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "poewiki"

_PROGRESSION_TABLE_RE = re.compile(
    r'<table class="wikitable[^"]*?skill-progression-table[^"]*?"[^>]*>'
    r"(?P<body><tbody.*?</tbody>)</table>",
    re.DOTALL,
)
_ROW_RE = re.compile(r"<tr[^>]*>(?P<cells>.*?)</tr>", re.DOTALL)
_HEADER_CELL_RE = re.compile(r"<th[^>]*>(?P<inner>.*?)</th>", re.DOTALL)
_DATA_CELL_RE = re.compile(r"<td[^>]*>(?P<inner>.*?)</td>", re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_ABBR_TITLE_RE = re.compile(r'<abbr[^>]*title="([^"]+)"', re.DOTALL)


class WikiLookupError(RuntimeError):
    pass


def _clean(text: str) -> str:
    """Strip HTML tags and decode entities down to a flat trimmed string."""
    text = _TAG_RE.sub("", text)
    text = html_std.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_header_label(cell_html: str) -> str:
    abbr = _ABBR_TITLE_RE.search(cell_html)
    if abbr:
        return abbr.group(1).strip()
    return _clean(cell_html)


def _parse_number(raw: str) -> int | float | str | None:
    if raw in ("", "—", "–"):
        return None
    compact = raw.replace(",", "")
    if re.fullmatch(r"-?\d+", compact):
        return int(compact)
    if re.fullmatch(r"-?\d+\.\d+", compact):
        return float(compact)
    return raw


def _parse_progression_table(body_html: str) -> dict[str, Any] | None:
    rows = _ROW_RE.findall(body_html)
    if not rows:
        return None
    header_cells = _HEADER_CELL_RE.findall(rows[0])
    if not header_cells:
        return None
    columns = [_extract_header_label(cell) for cell in header_cells]

    data_rows: list[dict[str, Any]] = []
    for row in rows[1:]:
        cells = _DATA_CELL_RE.findall(row)
        if len(cells) != len(columns):
            continue
        entry: dict[str, Any] = {}
        for col_name, cell_html in zip(columns, cells):
            entry[col_name] = _parse_number(_clean(cell_html))
        data_rows.append(entry)

    if not data_rows:
        return None
    return {"columns": columns, "rows": data_rows}


def _fetch_page_html(name: str) -> tuple[str, str]:
    """Return (canonical_url, html). Caches on disk by url-safe name."""
    safe = quote(name.strip().replace(" ", "_"), safe="")
    cache_file = _CACHE_DIR / f"{safe}.html"
    if cache_file.exists() and (time.time() - cache_file.stat().st_mtime) < _CACHE_TTL:
        return f"{_BASE}{safe}", cache_file.read_text(encoding="utf-8")

    url = f"{_BASE}{safe}"
    response = httpx.get(
        url,
        headers={"User-Agent": _USER_AGENT},
        timeout=_TIMEOUT,
        follow_redirects=True,
    )
    if response.status_code == 404:
        raise WikiLookupError(f"Page not found: {url}")
    response.raise_for_status()
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(response.text, encoding="utf-8")
    return str(response.url), response.text


def fetch_gem(name: str, level: int | None = None) -> dict[str, Any]:
    """Scrape the gem page and return a summary payload.

    Raises WikiLookupError if the page or progression table is missing.
    """
    canonical_url, html = _fetch_page_html(name)

    match = _PROGRESSION_TABLE_RE.search(html)
    if not match:
        raise WikiLookupError(
            f"No skill-progression table found at {canonical_url}. "
            "The page may be a disambiguation or a non-gem article."
        )

    table = _parse_progression_table(match.group("body"))
    if table is None:
        raise WikiLookupError(f"Failed to parse progression table at {canonical_url}")

    rows = table["rows"]
    level_column = next(
        (c for c in table["columns"] if c.lower() == "level"), table["columns"][0]
    )

    def row_for_level(target: int) -> dict[str, Any] | None:
        for row in rows:
            lvl = row.get(level_column)
            if isinstance(lvl, int) and lvl == target:
                return row
        return None

    first_row = rows[0]
    max_row = rows[-1]

    payload: dict[str, Any] = {
        "name": name,
        "source": canonical_url,
        "columns": table["columns"],
        "level_1": first_row,
        "level_max_in_wiki": max_row,
        "level_max_in_wiki_notice": (
            "The wiki lists base gem levels (typically up to 20) plus "
            "the levels reachable with +X to Level of Gems gear "
            "modifiers (often 21-23 or higher). Level numbers higher "
            "than 20 are only reachable in-game with the right gear."
        ),
    }

    if level is not None:
        specific = row_for_level(level)
        payload["level_requested"] = {
            "level": level,
            "data": specific,
            "available": specific is not None,
            "available_range": f"{first_row.get(level_column)}..{max_row.get(level_column)}",
        }

    return payload


