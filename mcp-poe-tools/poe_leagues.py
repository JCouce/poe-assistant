import logging
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_GGG_LEAGUES_URL = "https://api.pathofexile.com/leagues"
_USER_AGENT = "poe-assistant/0.1 (personal use)"
_REQUEST_TIMEOUT = 10.0
_CACHE_TTL = 3600.0

_PERMANENT_LEAGUE_IDS = ("Standard", "Hardcore")
_EXCLUDE_VARIANT_KEYWORDS = ("hardcore", "hc ", "ssf", "ruthless")

_cache: dict[str, Any] = {"data": None, "expires_at": 0.0}


def _is_base_variant(name: str) -> bool:
    lower = f" {name.lower()} "
    return not any(kw in lower for kw in _EXCLUDE_VARIANT_KEYWORDS)


def _fetch_poe1_leagues() -> list[str]:
    response = httpx.get(
        _GGG_LEAGUES_URL,
        headers={"User-Agent": _USER_AGENT},
        timeout=_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    leagues = response.json()

    challenge = [
        league
        for league in leagues
        if league.get("category", {}).get("id") != "Standard"
        and league.get("startAt")
        and _is_base_variant(league.get("name", league["id"]))
    ]
    challenge.sort(key=lambda league: league.get("startAt") or "", reverse=True)

    permanents = [
        league for league in leagues if league["id"] in _PERMANENT_LEAGUE_IDS
    ]

    return [league["id"] for league in challenge + permanents]


def get_poe1_leagues() -> list[str]:
    now = time.time()
    if _cache["data"] is not None and _cache["expires_at"] > now:
        return _cache["data"]

    try:
        result = _fetch_poe1_leagues()
    except Exception as exc:
        logger.warning("GGG leagues API unreachable: %s", exc)
        result = ["Standard", "Hardcore"]

    _cache["data"] = result
    _cache["expires_at"] = now + _CACHE_TTL
    return result
