"""Client for poe.ninja's internal /poe1/api/builds/* protobuf endpoints."""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

import protobuf_raw

logger = logging.getLogger(__name__)

_BASE = "https://poe.ninja"
_INDEX_STATE_URL = f"{_BASE}/poe1/api/data/index-state"
_USER_AGENT = "Mozilla/5.0 poe-yt-transcript/0.1 (personal use)"
_REQUEST_TIMEOUT = 15.0

_SNAPSHOT_CACHE_TTL = 600.0
_snapshot_cache: dict[str, Any] = {"data": None, "expires_at": 0.0}

_DICT_CACHE_DIR = (
    Path(__file__).resolve().parent.parent.parent / "data" / "ninja_dicts"
)


@dataclass(frozen=True)
class SnapshotVersion:
    url: str
    name: str
    type: str
    snapshot_name: str
    version: str


@dataclass(frozen=True)
class IndexState:
    snapshot_versions: list[SnapshotVersion]
    challenge_softcore_url: str
    challenge_softcore_name: str


_EXCLUDE_VARIANT_TOKENS = ("Hardcore", "HC ", "SSF", "Ruthless")


def _is_softcore_variant(name: str) -> bool:
    padded = f" {name} "
    return not any(token in padded for token in _EXCLUDE_VARIANT_TOKENS)


def fetch_index_state() -> IndexState:
    now = time.time()
    cached = _snapshot_cache["data"]
    if cached is not None and _snapshot_cache["expires_at"] > now:
        return cached

    response = httpx.get(
        _INDEX_STATE_URL,
        headers={"User-Agent": _USER_AGENT},
        timeout=_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    raw = response.json()

    versions = [
        SnapshotVersion(
            url=v["url"],
            name=v["name"],
            type=v["type"],
            snapshot_name=v["snapshotName"],
            version=v["version"],
        )
        for v in raw.get("snapshotVersions", [])
    ]

    build_leagues = raw.get("buildLeagues", [])
    softcore = next(
        (league for league in build_leagues if _is_softcore_variant(league["name"])),
        None,
    )
    if softcore is None:
        # Degrade gracefully to Standard if the heuristic ever fails.
        softcore = {"url": "standard", "name": "Standard"}

    state = IndexState(
        snapshot_versions=versions,
        challenge_softcore_url=softcore["url"],
        challenge_softcore_name=softcore["name"],
    )

    _snapshot_cache["data"] = state
    _snapshot_cache["expires_at"] = now + _SNAPSHOT_CACHE_TTL
    return state


def fetch_snapshot_list() -> list[SnapshotVersion]:
    return fetch_index_state().snapshot_versions


def current_challenge_league_url() -> str:
    return fetch_index_state().challenge_softcore_url


def find_snapshot(
    versions: list[SnapshotVersion],
    league_url: str,
    type_: str = "exp",
) -> SnapshotVersion | None:
    for v in versions:
        if v.url == league_url and v.type == type_:
            return v
    return None


@dataclass(frozen=True)
class BuildEntry:
    id: int
    name: str
    count: int


@dataclass(frozen=True)
class BuildCategory:
    plural: str
    singular: str
    entries: list[BuildEntry] = field(default_factory=list)


@dataclass(frozen=True)
class BuildSearchResult:
    league_url: str
    type: str
    snapshot_version: str
    total_characters: int
    categories: list[BuildCategory]


def fetch_dictionary(sha1_hash: str) -> list[str]:
    """Fetch the category dictionary for a given content-addressable hash.
    Persists decoded names on disk because the hash pins the content forever.
    """
    _DICT_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = _DICT_CACHE_DIR / f"{sha1_hash}.json"
    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    url = f"{_BASE}/poe1/api/builds/dictionary/{sha1_hash}"
    response = httpx.get(
        url,
        headers={"User-Agent": _USER_AGENT},
        timeout=_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    tree = protobuf_raw.decode(response.content)
    names = [
        item["str"]
        for item in protobuf_raw.as_list(tree.get(2, []))
        if isinstance(item, dict) and "str" in item
    ]
    cache_file.write_text(json.dumps(names, ensure_ascii=False), encoding="utf-8")
    return names


def fetch_build_search(
    league_url: str,
    *,
    type_: str = "exp",
    class_: str | None = None,
    skills: str | None = None,
    items: str | None = None,
) -> BuildSearchResult:
    snapshots = fetch_snapshot_list()
    snap = find_snapshot(snapshots, league_url, type_)
    if snap is None:
        raise ValueError(
            f"No snapshot available for league_url={league_url!r} type={type_!r}"
        )

    params: dict[str, str] = {"overview": league_url, "type": type_}
    if class_:
        params["class"] = class_
    if skills:
        params["skills"] = skills
    if items:
        params["items"] = items

    url = f"{_BASE}/poe1/api/builds/{snap.version}/search"
    response = httpx.get(
        url,
        params=params,
        headers={"User-Agent": _USER_AGENT},
        timeout=_REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    tree = protobuf_raw.decode(response.content)
    root = tree[1]["msg"]

    hash_map: dict[str, str] = {}
    for item in protobuf_raw.as_list(root.get(6, [])):
        m = item.get("msg", {})
        singular = m.get(1, {}).get("str")
        hsh = m.get(2, {}).get("str")
        if singular and hsh:
            hash_map[singular] = hsh

    dicts: dict[str, list[str]] = {
        singular: fetch_dictionary(h) for singular, h in hash_map.items()
    }

    categories: list[BuildCategory] = []
    for cat in protobuf_raw.as_list(root.get(2, [])):
        cm = cat.get("msg", {})
        plural = cm.get(1, {}).get("str", "")
        singular = cm.get(2, {}).get("str", "")
        names = dicts.get(singular, [])
        entries: list[BuildEntry] = []
        for raw_entry in protobuf_raw.as_list(cm.get(3, [])):
            em = raw_entry.get("msg", {}) if isinstance(raw_entry, dict) else {}
            # proto3 omits default (zero) values, so a missing id means id=0.
            entry_id = em.get(1, 0)
            entry_count = em.get(2, 0)
            if not isinstance(entry_id, int) or not isinstance(entry_count, int):
                continue
            entry_name = (
                names[entry_id]
                if 0 <= entry_id < len(names)
                else f"{singular}#{entry_id}"
            )
            entries.append(
                BuildEntry(id=entry_id, name=entry_name, count=entry_count)
            )
        entries.sort(key=lambda e: e.count, reverse=True)
        categories.append(
            BuildCategory(plural=plural, singular=singular, entries=entries)
        )

    total = root.get(1, 0)
    return BuildSearchResult(
        league_url=league_url,
        type=type_,
        snapshot_version=snap.version,
        total_characters=total if isinstance(total, int) else 0,
        categories=categories,
    )
