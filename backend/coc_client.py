"""Clash of Clans API client (via proxy) -> PlayerProfile.

The token is only ever sent in the Authorization header and never appears in errors or logs.
The API response is treated as untrusted: shapes are checked, names slugged, strings capped.
"""
from __future__ import annotations

import json
import logging
import re
import urllib.parse

import httpx
from fastapi import HTTPException

from backend.config import ROOT, settings
from shared.schemas import PlayerProfile

log = logging.getLogger("warmind.coc")
FAKE_PLAYER = ROOT / "data" / "fixtures" / "coc_player_fake.json"
MAX_RESPONSE_BYTES = 2_000_000

ERRORS = {
    400: (502, "Clash of Clans API rejected the request"),
    403: (502, "Clash of Clans API rejected the key (check the key's allowed IP / proxy)"),
    404: (404, "player not found"),
    429: (503, "Clash of Clans API rate limit, try again shortly"),
    503: (503, "Clash of Clans API is in maintenance"),
}


def slug(name: str) -> str:
    """'Hog Rider' -> 'hog_rider', 'P.E.K.K.A' -> 'pekka'."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower().replace(".", "")).strip("_")[:40]


async def fetch_player(tag: str) -> dict:
    """tag must already be normalized by security.normalize_tag."""
    if settings.coc_fake:
        data = json.loads(FAKE_PLAYER.read_text(encoding="utf-8"))
        data["tag"] = tag
        return data
    if not settings.coc_token:
        raise HTTPException(503, "Clash of Clans API key is not configured on the server")

    url = f"{settings.coc_base}/players/{urllib.parse.quote(tag, safe='')}"
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            r = await client.get(url, headers={"Authorization": f"Bearer {settings.coc_token}",
                                               "Accept": "application/json"})
    except httpx.HTTPError as e:
        log.warning("CoC API unreachable: %s", type(e).__name__)
        raise HTTPException(502, "Clash of Clans API is unreachable") from None

    if r.status_code != 200:
        status, msg = ERRORS.get(r.status_code, (502, "Clash of Clans API error"))
        log.warning("CoC API returned HTTP %s", r.status_code)
        raise HTTPException(status, msg)
    if len(r.content) > MAX_RESPONSE_BYTES:
        raise HTTPException(502, "Clash of Clans API response too large")
    try:
        return r.json()
    except ValueError:
        raise HTTPException(502, "Clash of Clans API returned invalid JSON") from None


def to_profile(data: dict, tag: str, saved: PlayerProfile | None) -> PlayerProfile:
    """Map the API player JSON to our profile, keeping fields the API can't know (manual edits)."""
    try:
        def levels(key: str) -> dict[str, int]:
            out = {}
            for item in data.get(key, [])[:200]:
                if item.get("village") == "home":
                    out[slug(str(item["name"]))] = max(0, min(int(item["level"]), 100))
            return out

        th = int(data["townHallLevel"])
        if not 1 <= th <= 17:
            raise ValueError("townHallLevel out of range")
        profile = PlayerProfile(tag=tag, name=str(data.get("name", ""))[:30], town_hall=th,
                                troops=levels("troops"), heroes=levels("heroes"))
    except (KeyError, TypeError, ValueError, AttributeError) as e:  # any malformed shape -> 502, never 500
        log.warning("unexpected CoC API player shape: %s", e)
        raise HTTPException(502, "unexpected response from Clash of Clans API") from None

    if saved:  # the API can't see these; they come from the edit form / builder screenshot
        profile.heroes_upgrading = saved.heroes_upgrading
        profile.builders_free = saved.builders_free
        profile.lab_busy_until = saved.lab_busy_until
        profile.war_days = saved.war_days
    return profile
