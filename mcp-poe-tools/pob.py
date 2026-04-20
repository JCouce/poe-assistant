"""Parser for Path of Building shared builds (pobb.in / pastebin / raw code)."""

from __future__ import annotations

import base64
import re
import xml.etree.ElementTree as ET
import zlib

import httpx

USER_AGENT = "Mozilla/5.0 poe-assistant/0.1 (personal use)"
TIMEOUT = 15.0

VALID_SECTIONS = ("build", "skills", "items", "stats", "config")


class PobError(Exception):
    pass


def _resolve_url(source: str) -> str:
    s = source.strip()
    m = re.match(r"https?://pobb\.in/([A-Za-z0-9_-]+)(/raw)?/?$", s)
    if m:
        return f"https://pobb.in/{m.group(1)}/raw"
    m = re.match(r"https?://pastebin\.com/(?:raw/)?([A-Za-z0-9]+)/?$", s)
    if m:
        return f"https://pastebin.com/raw/{m.group(1)}"
    raise PobError(f"Unsupported URL: {s}")


def _fetch_raw_code(source: str) -> str:
    s = source.strip()
    if s.startswith("http://") or s.startswith("https://"):
        url = _resolve_url(s)
        r = httpx.get(
            url,
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
            follow_redirects=True,
        )
        r.raise_for_status()
        return r.text.strip()
    return s


def _decode(code: str) -> str:
    try:
        data = base64.urlsafe_b64decode(code + "==")
        return zlib.decompress(data).decode("utf-8")
    except Exception as exc:
        raise PobError(f"Failed to decode PoB code: {exc}") from exc


def fetch_pob(source: str, section: str | None = None) -> str:
    """Fetch a PoB, decode it, and render the requested section(s) as markdown."""
    code = _fetch_raw_code(source)
    xml = _decode(code)
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise PobError(f"Invalid PoB XML: {exc}") from exc

    if section:
        key = section.strip().lower()
        if key not in VALID_SECTIONS:
            raise PobError(
                f"Unknown section {section!r}. Valid: {', '.join(VALID_SECTIONS)}"
            )
        sections = (key,)
    else:
        sections = VALID_SECTIONS

    renderers = {
        "build": _render_build,
        "skills": _render_skills,
        "items": _render_items,
        "stats": _render_stats,
        "config": _render_config,
    }
    return "\n\n".join(renderers[s](root) for s in sections)


# ── renderers ──────────────────────────────────────────────────────


def _fmt_num(v: str) -> str:
    try:
        n = float(v)
    except (TypeError, ValueError):
        return v
    if abs(n) >= 1000:
        return f"{int(n):,}" if n == int(n) else f"{n:,.2f}"
    if n == int(n):
        return str(int(n))
    return f"{n:.2f}"


def _render_build(root: ET.Element) -> str:
    b = root.find("Build")
    if b is None:
        return "## Build\n(missing)"
    a = b.attrib
    lines = [
        "## Build",
        f"- Class: {a.get('className','?')} / {a.get('ascendClassName','?')}",
        f"- Level: {a.get('level','?')}",
        f"- Bandit: {a.get('bandit','?')}",
        f"- Pantheon: {a.get('pantheonMajorGod','?')} / {a.get('pantheonMinorGod','?')}",
        f"- Main socket group: {a.get('mainSocketGroup','?')}",
    ]
    td = b.find("TimelessData")
    if td is not None and td.attrib.get("searchList"):
        notables = re.findall(r"[a-z_]+_notable_\w+", td.attrib["searchList"])
        if notables:
            lines.append(f"- Timeless notables: {', '.join(notables)}")
    return "\n".join(lines)


def _render_skills(root: ET.Element) -> str:
    sk = root.find("Skills")
    if sk is None:
        return "## Skills\n(missing)"
    active_id = str(sk.attrib.get("activeSkillSet", "1"))
    sets = sk.findall("SkillSet")
    target = next((s for s in sets if str(s.attrib.get("id")) == active_id), None)
    if target is None and sets:
        target = sets[0]
    build = root.find("Build")
    main_group_idx = (
        int(build.attrib.get("mainSocketGroup", "0")) if build is not None else 0
    )
    lines = [f"## Skills (active set: {active_id})"]
    other = [
        s.attrib.get("title") or s.attrib.get("id", "?")
        for s in sets
        if str(s.attrib.get("id")) != active_id
    ]
    if other:
        lines.append(f"- Other SkillSets: {', '.join(other)}")
    if target is None:
        lines.append("(no SkillSet)")
        return "\n".join(lines)
    for idx, skill in enumerate(target.findall("Skill"), 1):
        label = (skill.attrib.get("label") or "").strip()
        enabled = skill.attrib.get("enabled", "true") != "false"
        hdr = f"Group {idx}"
        if label:
            hdr += f" · {label}"
        if idx == main_group_idx:
            hdr += " · MAIN"
        if not enabled:
            hdr += " · disabled"
        lines.append(f"\n### {hdr}")
        active_gem_idx = int(skill.attrib.get("mainActiveSkill", "0"))
        for gidx, g in enumerate(skill.findall("Gem"), 1):
            name = g.attrib.get("nameSpec") or g.attrib.get("skillId") or "(unnamed)"
            lvl = g.attrib.get("level", "?")
            q = g.attrib.get("quality", "0")
            gem_enabled = g.attrib.get("enabled", "true") != "false"
            marks = []
            if gidx == active_gem_idx:
                marks.append("active")
            if not gem_enabled:
                marks.append("disabled")
            suffix = f" ({', '.join(marks)})" if marks else ""
            lines.append(f"- {name} · L{lvl} Q{q}{suffix}")
    return "\n".join(lines)


_GEAR_SLOT_ORDER = [
    "Weapon 1",
    "Weapon 2",
    "Helmet",
    "Body Armour",
    "Gloves",
    "Boots",
    "Amulet",
    "Ring 1",
    "Ring 2",
    "Ring 3",
    "Belt",
    "Flask 1",
    "Flask 2",
    "Flask 3",
    "Flask 4",
    "Flask 5",
]


def _is_gear_slot(name: str) -> bool:
    if not name:
        return False
    if "Abyssal Socket" in name:
        return False
    if "Swap" in name:
        return False
    if "Graft" in name:
        return False
    return True


def _render_items(root: ET.Element) -> str:
    items_el = root.find("Items")
    if items_el is None:
        return "## Items\n(missing)"
    active_id = str(items_el.attrib.get("activeItemSet", "1"))
    itemmap: dict[str, str] = {}
    for it in items_el.findall("Item"):
        iid = it.attrib.get("id")
        if iid:
            itemmap[iid] = (it.text or "").strip()

    sets = items_el.findall("ItemSet")
    target = next((s for s in sets if str(s.attrib.get("id")) == active_id), None)
    if target is None and sets:
        target = sets[0]

    lines = [f"## Items (active set: {active_id})"]
    other = [
        s.attrib.get("title") or s.attrib.get("id", "?")
        for s in sets
        if str(s.attrib.get("id")) != active_id
    ]
    if other:
        lines.append(f"- Other ItemSets: {', '.join(other)}")
    if target is None:
        lines.append("(no ItemSet)")
        return "\n".join(lines)

    slot_to_item: dict[str, str] = {}
    for sl in target.findall("Slot"):
        name = sl.attrib.get("name", "")
        iid = sl.attrib.get("itemId", "0")
        if iid and iid != "0" and _is_gear_slot(name):
            slot_to_item[name] = iid
    gear_ids = set(slot_to_item.values())
    jewel_texts = [
        itemmap[iid] for iid in itemmap if iid not in gear_ids and itemmap[iid]
    ]

    lines.append("\n### Gear")
    shown: set[str] = set()
    for slot in _GEAR_SLOT_ORDER:
        if slot in slot_to_item:
            lines.append(f"\n#### {slot}")
            lines.append("```")
            lines.append(itemmap.get(slot_to_item[slot], "(missing)"))
            lines.append("```")
            shown.add(slot)
    for slot, iid in slot_to_item.items():
        if slot in shown:
            continue
        lines.append(f"\n#### {slot}")
        lines.append("```")
        lines.append(itemmap.get(iid, "(missing)"))
        lines.append("```")

    if jewel_texts:
        lines.append(f"\n### Jewels ({len(jewel_texts)})")
        for jt in jewel_texts:
            lines.append("```")
            lines.append(jt)
            lines.append("```")

    return "\n".join(lines)


_STAT_WHITELIST = [
    "TotalDPS",
    "AverageDamage",
    "Speed",
    "CritChance",
    "CritMultiplier",
    "HitChance",
    "Life",
    "LifeUnreserved",
    "EnergyShield",
    "Mana",
    "ManaUnreserved",
    "Armour",
    "Evasion",
    "SpellSuppressionChance",
    "PhysicalDamageReduction",
    "FireResist",
    "ColdResist",
    "LightningResist",
    "ChaosResist",
    "TotalEHP",
]


def _render_stats(root: ET.Element) -> str:
    b = root.find("Build")
    if b is None:
        return "## Stats\n(missing)"
    statmap = {
        ps.attrib.get("stat", ""): ps.attrib.get("value", "")
        for ps in b.findall("PlayerStat")
    }
    lines = ["## Stats"]
    for k in _STAT_WHITELIST:
        if k in statmap:
            lines.append(f"- {k}: {_fmt_num(statmap[k])}")
    return "\n".join(lines)


def _render_config(root: ET.Element) -> str:
    c = root.find("Config")
    if c is None:
        return "## Config\n(missing)"
    active_id = str(c.attrib.get("activeConfigSet", "1"))
    sets = c.findall("ConfigSet")
    target = next((s for s in sets if str(s.attrib.get("id")) == active_id), None)
    if target is None and sets:
        target = sets[0]
    if target is None:
        return "## Config\n(no ConfigSet)"
    title = target.attrib.get("title", "(none)")
    lines = [f"## Config (active: {active_id}, title: {title})"]
    for inp in target.findall("Input"):
        name = inp.attrib.get("name", "")
        for k in ("boolean", "number", "string"):
            if k in inp.attrib:
                lines.append(f"- {name} = {inp.attrib[k]}")
                break
    return "\n".join(lines)
