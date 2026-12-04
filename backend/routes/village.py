"""Village Room: saved profile -> Economy agent -> CP-SAT solver -> Chief Reviewer -> timeline."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator

from agents.village_flow import plan_village
from backend import db
from backend.security import normalize_tag, rate_limit
from shared.schemas import PlayerProfile

router = APIRouter(prefix="/api/village", tags=["village"])


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: datetime | None = None  # plan "as if now were"; for demos/tests. Default: now (UTC)

    @field_validator("start")
    @classmethod
    def near_now(cls, v):
        if v is not None:
            now = datetime.now(timezone.utc)
            vv = v if v.tzinfo else v.replace(tzinfo=timezone.utc)
            if abs(vv - now) > timedelta(days=366):
                raise ValueError("start must be within a year of today")
        return v


@router.post("/{tag}/plan", dependencies=[Depends(rate_limit("simulate"))])
def plan(tag: str, req: PlanRequest | None = None) -> dict:
    """Returns the schedule (hours from `start`), unscheduled items, and the agent events."""
    tag = normalize_tag(tag)
    raw = db.get_profile(tag)
    if not raw:
        raise HTTPException(404, "no saved profile; call POST /api/profile/{tag}/refresh first")
    start = (req.start if req and req.start else datetime.now(timezone.utc))
    return plan_village(PlayerProfile.model_validate_json(raw), start)
