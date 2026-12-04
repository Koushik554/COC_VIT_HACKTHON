"""Player profile: CoC API -> SQLite, plus the manual edit form (things the API can't see).

Tags go in the URL WITHOUT '#', e.g. /api/profile/2PP (a raw '#' would be cut off by the browser).
"""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend import db
from backend.coc_client import fetch_player, to_profile
from backend.security import normalize_tag, rate_limit, require_write_key
from shared.schemas import PlayerProfile

router = APIRouter(prefix="/api/profile", tags=["profile"])
HEROES = {"barbarian_king", "archer_queen", "grand_warden", "royal_champion",
          "minion_prince", "dragon_duke"}


def _saved(tag: str) -> PlayerProfile | None:
    raw = db.get_profile(tag)
    return PlayerProfile.model_validate_json(raw) if raw else None


@router.get("/{tag}")
def get_profile(tag: str) -> PlayerProfile:
    p = _saved(normalize_tag(tag))
    if not p:
        raise HTTPException(404, "no saved profile; call POST /api/profile/{tag}/refresh first")
    return p


@router.post("/{tag}/refresh", dependencies=[Depends(require_write_key), Depends(rate_limit("coc"))])
async def refresh_profile(tag: str) -> PlayerProfile:
    """Pull troop/hero levels from the CoC API, keep the manual fields, save."""
    tag = normalize_tag(tag)
    profile = to_profile(await fetch_player(tag), tag, _saved(tag))
    db.save_profile(tag, profile.model_dump_json())
    return profile


class ProfileEdit(BaseModel):
    """Only these fields can be edited by hand. extra='forbid' blocks mass assignment
    (e.g. a client sending town_hall=99 or troops={...})."""
    model_config = ConfigDict(extra="forbid")

    heroes_upgrading: list[str] | None = Field(None, max_length=6)
    builders_free: int | None = Field(None, ge=0, le=6)
    lab_busy_until: datetime | None = None
    war_days: list[date] | None = Field(None, max_length=31)

    @field_validator("heroes_upgrading")
    @classmethod
    def known_heroes(cls, v):
        if v is not None and any(h not in HEROES for h in v):
            raise ValueError(f"unknown hero; allowed: {sorted(HEROES)}")
        return sorted(set(v)) if v is not None else v


@router.patch("/{tag}", dependencies=[Depends(require_write_key), Depends(rate_limit("write"))])
def edit_profile(tag: str, edit: ProfileEdit) -> PlayerProfile:
    tag = normalize_tag(tag)
    p = _saved(tag)
    if not p:
        raise HTTPException(404, "no saved profile; refresh it from the API first")
    if edit.heroes_upgrading is not None:
        p.heroes_upgrading = edit.heroes_upgrading
    if edit.builders_free is not None:
        p.builders_free = edit.builders_free
    if edit.lab_busy_until is not None:
        p.lab_busy_until = edit.lab_busy_until.isoformat()
    if edit.war_days is not None:
        p.war_days = sorted({d.isoformat() for d in edit.war_days})
    db.save_profile(tag, p.model_dump_json())
    return p
