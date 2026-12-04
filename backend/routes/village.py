"""Village Room: saved profile -> Economy agent -> CP-SAT solver -> Chief Reviewer -> timeline."""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from agents.village_flow import plan_village
from backend import db, metrics
from backend.tracing import observe, update
from backend.security import normalize_tag, rate_limit
from shared.schemas import PlayerProfile

router = APIRouter(prefix="/api/village", tags=["village"])


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: datetime | None = None  # plan "as if now were"; for demos/tests. Default: now (UTC)
    goal: str | None = Field(None, max_length=200)  # e.g. "attack with balloons"; untrusted, fenced in the prompt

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
    t0 = time.monotonic()
    with observe("village_plan", as_type="agent", input={"tag": tag}) as obs:
        result = plan_village(PlayerProfile.model_validate_json(raw), start, req.goal if req else None)
        update(obs, output={"events": result["events"], "verified": result["verified"]})
    metrics.record("village_plan", time.monotonic() - t0)
    return result
