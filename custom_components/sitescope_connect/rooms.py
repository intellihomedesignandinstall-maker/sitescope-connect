"""Make the job's floors and rooms (areas) in Home Assistant, from the room list SiteScope sends (sitescope-home.json).

Only adds: a floor or room that already exists is used as it is (a room with no floor gets the job's floor). Nothing is
renamed, moved or deleted. The configuration package targets rooms by id; when Home Assistant gives a room a different
id than SiteScope expected (it spells some names differently, or a room of that name already exists), the package is
pointed at the room's real id before it's written (retarget below).
"""

from __future__ import annotations

import json
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, floor_registry as fr


def apply_rooms(hass: HomeAssistant, home_json: str) -> dict[str, Any]:
    """Create what's missing. Returns what was done, for the notice shown to the installer."""
    out: dict[str, Any] = {"floors": [], "areas": [], "floor_set": [], "mismatch": []}
    try:
        home = json.loads(home_json or "{}")
    except ValueError:
        return out
    floors_in = home.get("floors") if isinstance(home.get("floors"), list) else []
    areas_in = home.get("areas") if isinstance(home.get("areas"), list) else []
    freg, areg = fr.async_get(hass), ar.async_get(hass)

    floor_ids: dict[str, str] = {}
    for f in floors_in:
        name = str(f.get("name") or "").strip() if isinstance(f, dict) else ""
        if not name:
            continue
        entry = freg.async_get_floor_by_name(name)
        if entry is None:
            level = f.get("level")
            entry = freg.async_create(name, level=level if isinstance(level, int) else None)
            out["floors"].append(name)
        floor_ids[name] = entry.floor_id

    for a in areas_in:
        if not isinstance(a, dict):
            continue
        want, name = str(a.get("id") or ""), str(a.get("name") or "").strip()
        if not name:
            continue
        floor_id = floor_ids.get(str(a.get("floor") or ""))
        entry = (areg.async_get_area(want) if want else None) or areg.async_get_area_by_name(name)
        if entry is None:
            entry = areg.async_create(name, floor_id=floor_id)
            out["areas"].append(name)
        elif entry.floor_id is None and floor_id:
            areg.async_update(entry.id, floor_id=floor_id)
            out["floor_set"].append(name)
        if want and entry.id != want:
            out["mismatch"].append({"name": name, "expected": want, "actual": entry.id})
    return out


def retarget(package: str, mismatch: list[dict[str, str]]) -> str:
    """Point the package's area_id lists at the rooms' real ids. Only list lines that are exactly "- <id>" change."""
    ids = {m["expected"]: m["actual"] for m in mismatch}
    if not ids:
        return package
    # one pass, so a room whose real id is another room's expected id is never changed twice
    pat = re.compile(r"(?m)^(\s+- )(" + "|".join(re.escape(k) for k in sorted(ids, key=len, reverse=True)) + r")$")
    return pat.sub(lambda x: x.group(1) + ids[x.group(2)], package)


def describe(done: dict[str, Any]) -> str:
    """The installer's notice, in plain words."""
    lines = []
    if done["floors"]:
        lines.append("Floors added: " + ", ".join(done["floors"]) + ".")
    if done["areas"]:
        lines.append("Rooms added: " + ", ".join(done["areas"]) + ".")
    if done["floor_set"]:
        lines.append("Floor set on existing rooms: " + ", ".join(done["floor_set"]) + ".")
    if not lines:
        lines.append("All the job's floors and rooms were already in Home Assistant.")
    if done["mismatch"]:
        lines.append("Scripts pointed at these rooms' ids: " + ", ".join(f"{m['name']} ({m['actual']})" for m in done["mismatch"]) + ".")
    lines.append("\nNext: add the integrations and put each device in its room (see /config/sitescope/README.txt).")
    return "\n".join(lines)
